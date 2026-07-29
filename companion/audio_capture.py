"""
Microphone audio capture with voice activity detection (VAD).

Captures speech utterances from the default microphone at 16 kHz, 16-bit
signed-integer, mono PCM format.  An energy-based VAD (using ``audioop.rms``)
decides when an utterance begins and ends.

Backend selection (checked at import time):
    1. ``sounddevice`` – preferred, if installed.
    2. ``ffmpeg`` subprocess – reliable fallback, especially on Windows
       (uses ``dshow`` / ``avfoundation`` / ``pulse`` per platform).

Usage::

    async def on_utterance(pcm_bytes: bytes) -> None:
        ...

    capture = AudioCapture()
    capture.set_on_utterance(on_utterance)
    await capture.start_capture()
    # ... run your event loop ...
    await capture.stop_capture()
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from typing import AsyncIterator, Callable, Optional

logger = logging.getLogger(__name__)


SAMPLE_RATE: int = 16000
"""Target sample rate in Hz."""

CHUNK_SIZE: int = 1024
"""Number of audio frames per processing chunk."""

SILENCE_THRESHOLD: int = 500
"""RMS energy threshold below which audio is treated as silence."""

SILENCE_DURATION: float = 1.2
"""Seconds of sustained silence before an utterance is considered finished."""

MAX_UTTERANCE_DURATION: float = 30.0
"""Hard cap on utterance length in seconds."""

_FRAMES_PER_CHUNK_S: float = CHUNK_SIZE / SAMPLE_RATE
"""Duration of a single chunk in seconds (~64 ms)."""


try:
    import audioop
except ImportError:
    import audioop_lts as audioop


_HAS_SOUNDDEVICE: bool = False
try:
    import sounddevice as sd

    _HAS_SOUNDDEVICE = True
except ImportError:
    pass

_HAS_FFMPEG: bool = False
try:
    _creationflags = 0
    if sys.platform == "win32":
        _creationflags = subprocess.CREATE_NO_WINDOW
    proc = subprocess.run(
        ["ffmpeg", "-version"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_creationflags,
    )
    _HAS_FFMPEG = proc.returncode == 0
except (FileNotFoundError, OSError):
    pass




class AudioCaptureError(Exception):
    """Raised when audio capture cannot be initialised or encounters a fatal
    runtime error."""




class AudioCapture:
    """Microphone audio capture with energy-based voice activity detection.

    The capture loop reads audio chunks from the default microphone,
    computes RMS energy on each chunk, and accumulates an *utterance buffer*
    whenever speech-level energy is present.  After ``silence_duration``
    seconds of below-threshold energy the accumulated buffer is dispatched
    to the registered callback as raw 16-bit mono PCM ``bytes``.

    Parameters
    ----------
    sample_rate : int
        Target sample rate (default 16000).
    chunk_size : int
        Frames per chunk (default 1024).
    silence_threshold : int
        RMS energy threshold for speech detection (default 500).
    silence_duration : float
        Seconds of silence before an utterance ends (default 1.2).
    max_utterance_duration : float
        Maximum utterance length in seconds (default 30.0).
    device_name : str or None
        Optional device name hint (backend-dependent).  ``None`` selects the
        system default input device.
    """

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        chunk_size: int = CHUNK_SIZE,
        silence_threshold: int = SILENCE_THRESHOLD,
        silence_duration: float = SILENCE_DURATION,
        max_utterance_duration: float = MAX_UTTERANCE_DURATION,
        device_name: Optional[str] = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self.silence_threshold = silence_threshold
        self.silence_duration = silence_duration
        self.max_utterance_duration = max_utterance_duration
        self.device_name = device_name

        self._callback: Optional[Callable[[bytes], None]] = None
        self._running = False
        self._task: Optional[asyncio.Task[None]] = None
        self._ffmpeg_proc: Optional[subprocess.Popen] = None

        if _HAS_SOUNDDEVICE:
            self._backend: str = "sounddevice"
            logger.info("Audio capture backend: sounddevice")
        elif _HAS_FFMPEG:
            self._backend = "ffmpeg"
            logger.info("Audio capture backend: ffmpeg subprocess")
        else:
            raise AudioCaptureError(
                "No audio-capture backend is available.  Install sounddevice "
                "(``pip install sounddevice``) or make sure ffmpeg is on PATH."
            )

        logger.debug(
            "AudioCapture(%s)  sample_rate=%d  chunk_size=%d  "
            "silence_threshold=%d  silence_duration=%.1f  "
            "max_utterance_duration=%.1f",
            self._backend,
            sample_rate,
            chunk_size,
            silence_threshold,
            silence_duration,
            max_utterance_duration,
        )


    def set_on_utterance(self, callback: Callable[[bytes], None]) -> None:
        """Register a callback invoked with PCM data when an utterance ends.

        The callback receives ``bytes`` of 16-bit signed-integer mono PCM
        audio sampled at ``self.sample_rate``.

        Parameters
        ----------
        callback :
            A synchronous callable.  It is dispatched via
            ``loop.call_soon_threadsafe`` so it runs on the event-loop
            thread and will not be called concurrently.
        """
        self._callback = callback

    async def start_capture(self) -> None:
        """Begin the capture loop in a background asyncio task.

        Raises
        ------
        AudioCaptureError
            If capture is already running.
        RuntimeError
            If no utterance callback has been registered yet.
        """
        if self._running:
            raise AudioCaptureError("Capture is already running.")

        if self._callback is None:
            raise RuntimeError(
                "set_on_utterance() must be called before start_capture()."
            )

        self._running = True
        if self._backend == "sounddevice":
            self._task = asyncio.create_task(self._capture_loop_sounddevice())
        else:
            self._task = asyncio.create_task(self._capture_loop_ffmpeg())

        logger.info("Capture started (backend=%s)", self._backend)

    async def stop_capture(self) -> None:
        """Stop the capture loop and wait for the background task to finish."""
        self._running = False

        if self._ffmpeg_proc is not None and self._ffmpeg_proc.poll() is None:
            try:
                self._ffmpeg_proc.kill()
                self._ffmpeg_proc.wait(timeout=5)
            except Exception:
                pass
            self._ffmpeg_proc = None

        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Capture stopped.")


    def _detect_speech(self, chunk: bytes) -> bool:
        """Return ``True`` if *chunk* contains speech-level energy.

        Uses ``audioop.rms(chunk, 2)`` and compares the result against
        ``self.silence_threshold``.

        Parameters
        ----------
        chunk :
            Raw 16-bit signed-integer mono PCM data.

        Returns
        -------
        bool
            ``True`` when RMS energy exceeds the silence threshold.
        """
        if len(chunk) < 2:
            return False
        try:
            rms = audioop.rms(chunk, 2)
        except audioop.error as exc:
            logger.warning("audioop.rms failed on %d-byte chunk: %s", len(chunk), exc)
            return False
        return rms > self.silence_threshold

    def _process_chunk_stream(
        self,
        chunk_iter,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Synchronous VAD state machine over an iterable of PCM chunks.

        Intended to run inside a thread executor so that blocking reads do
        not stall the event loop.  The utterance callback is dispatched via
        ``loop.call_soon_threadsafe``.

        Parameters
        ----------
        chunk_iter :
            An iterable (typically a generator) yielding ``bytes`` chunks of
            16-bit mono PCM audio.
        loop :
            The running event loop, used to schedule the callback safely
            from another thread.
        """
        utterance_buffer: list[bytes] = []
        speech_detected = False
        silence_frames = 0
        total_frames = 0
        silence_timeout_frames = int(
            self.silence_duration * self.sample_rate / self.chunk_size
        )
        max_frames = int(
            self.max_utterance_duration * self.sample_rate / self.chunk_size
        )

        def _flush() -> None:
            """Dispatch the accumulated utterance to the callback."""
            nonlocal utterance_buffer, speech_detected, silence_frames, total_frames
            if utterance_buffer and self._callback is not None:
                data = b"".join(utterance_buffer)
                duration = len(data) / (self.sample_rate * 2)
                logger.info(
                    "Utterance complete: %.2f seconds, %d bytes",
                    duration,
                    len(data),
                )
                try:
                    loop.call_soon_threadsafe(self._callback, data)
                except Exception:
                    logger.exception("Utterance callback raised an exception")
            utterance_buffer.clear()
            speech_detected = False
            silence_frames = 0
            total_frames = 0

        for chunk in chunk_iter:
            if not self._running:
                break

            is_speech = self._detect_speech(chunk)

            if is_speech:
                if not speech_detected:
                    speech_detected = True
                    silence_frames = 0
                    total_frames = 0
                else:
                    silence_frames = 0

                utterance_buffer.append(chunk)
                total_frames += 1

            else:
                if speech_detected:
                    silence_frames += 1
                    utterance_buffer.append(chunk)
                    total_frames += 1

                    if silence_frames >= silence_timeout_frames:
                        _flush()

            if speech_detected and total_frames >= max_frames:
                logger.info("Max utterance duration reached, flushing.")
                _flush()

        if speech_detected:
            _flush()


    async def _capture_loop_sounddevice(self) -> None:
        """Async capture loop using ``sounddevice.RawInputStream``.

        Reads chunks in a thread executor and feeds them through the VAD
        state machine.
        """
        import sounddevice as sd

        info = sd.query_devices(kind="input")
        logger.info(
            "sounddevice input: %s  max_input_channels=%d  "
            "default_samplerate=%.0f",
            info["name"],
            info["max_input_channels"],
            info["default_samplerate"],
        )

        def _generator():
            """Generate PCM chunks from the default microphone."""
            device = self.device_name
            with sd.RawInputStream(
                samplerate=self.sample_rate,
                blocksize=self.chunk_size,
                device=device,
                channels=1,
                dtype="int16",
            ) as stream:
                while self._running:
                    chunk, _overflowed = stream.read(self.chunk_size)
                    yield bytes(chunk)

        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(None, self._process_chunk_stream, _generator(), loop)
        except Exception:
            logger.exception("sounddevice capture loop failed")
            raise
        finally:
            self._running = False


    @staticmethod
    def _ffmpeg_device_args() -> list[str]:
        """Return platform-specific ``ffmpeg`` input arguments.

        On Windows, prioritises loopback devices (Stereo Mix, etc.) so
        we capture ALL system audio including Discord VC voices.
        Falls back to a microphone if no loopback is available.
        """
        if sys.platform == "win32":
            device = AudioCapture._detect_windows_audio_device()
            return ["-f", "dshow", "-i", f"audio={device}"]
        if sys.platform == "darwin":
            return ["-f", "avfoundation", "-i", ":default"]
        return ["-f", "pulse", "-i", "default"]

    @staticmethod
    def _detect_windows_audio_device() -> str:
        """Run ffmpeg -list_devices and pick the best audio device.

        Priority:
          1. Loopback / playback-monitor devices (Stereo Mix, What U Hear, etc.)
          2. Any other (audio) device (microphone)

        A loopback device captures system output — including everything
        played through the speakers/headphones, i.e. Discord voice audio.
        """
        import re

        LOOPBACK_KEYWORDS = [
            "stereo mix", "what u hear", "wave out mix",
            "loopback", "playback", "monitor", "output",
        ]

        try:
            result = subprocess.run(
                ["ffmpeg", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW
                if sys.platform == "win32"
                else 0,
                timeout=10,
            )
        except Exception:
            logger.warning("Could not run ffmpeg -list_devices")
            return "default"

        audio_devices: list[str] = []
        for line in result.stderr.splitlines():
            m = re.search(r'"([^"]+)"\s+\(audio\)', line)
            if m:
                audio_devices.append(m.group(1))

        if not audio_devices:
            logger.warning("No audio devices found")
            return "default"

        for device in audio_devices:
            for kw in LOOPBACK_KEYWORDS:
                if kw in device.lower():
                    logger.info("Using loopback device: %s", device)
                    return device

        logger.info("No loopback device found; using: %s", audio_devices[0])
        logger.warning(
            "To capture Discord VC audio, enable Stereo Mix or install VB-Cable "
            "(https://vb-audio.com/Cable/)"
        )
        return audio_devices[0]

    async def _capture_loop_ffmpeg(self) -> None:
        """Async capture loop using an ``ffmpeg`` subprocess.

        Spawns ``ffmpeg`` to capture from the default microphone, piping
        raw 16-bit mono PCM to stdout.  Chunks are read on a background
        thread (via ``run_in_executor``) and fed through the VAD state
        machine.  Uses ``subprocess.Popen`` (not ``asyncio.create_subprocess_exec``)
        so that blocking stdout reads on the worker thread work correctly.

        On Windows the subprocess is spawned with ``CREATE_NO_WINDOW`` to
        suppress a console window.
        """
        cmd: list[str] = [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            *self._ffmpeg_device_args(),
            "-ac",
            "1",
            "-ar",
            str(self.sample_rate),
            "-f",
            "s16le",
            "pipe:1",
        ]

        logger.info("Spawning ffmpeg: %s", " ".join(cmd))

        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NO_WINDOW

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )
        self._ffmpeg_proc = proc

        loop = asyncio.get_running_loop()

        def _iter_chunks():
            """Read PCM frames from ffmpeg stdout, yielding chunk-sized blocks."""
            buf = b""
            chunk_bytes = self.chunk_size * 2
            while self._running:
                try:
                    raw = proc.stdout.read(chunk_bytes)
                except Exception:
                    logger.exception("Error reading ffmpeg stdout")
                    break
                if not raw:
                    logger.warning("ffmpeg stdout pipe closed (end of stream)")
                    break
                buf += raw
                while len(buf) >= chunk_bytes:
                    yield buf[:chunk_bytes]
                    buf = buf[chunk_bytes:]

        try:
            await loop.run_in_executor(
                None, self._process_chunk_stream, _iter_chunks(), loop
            )
        except Exception:
            logger.exception("ffmpeg capture loop failed")
            raise
        finally:
            self._running = False
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if proc.stderr is not None:
                stderr_data = await proc.stderr.read()
                if stderr_data:
                    logger.debug("ffmpeg stderr: %s", stderr_data.decode("utf-8", errors="replace"))
