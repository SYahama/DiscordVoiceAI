"""
Speech-to-text engine wrapping the SpeechRecognition library.

Provides an asynchronous interface for transcribing raw PCM audio data
(16 kHz, 16-bit, mono) via Google's free speech recognition API.  All
blocking I/O is offloaded to a dedicated thread executor so the caller's
event loop is never blocked.
"""

from __future__ import annotations

import asyncio
import io
import logging
import struct
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Optional

import speech_recognition as sr

logger = logging.getLogger(__name__)




@dataclass
class STTConfig:
    """Configuration parameters for the STT engine.

    Attributes:
        language: IETF BCP 47 language tag passed to the recognizer
            (e.g. ``"en-US"``, ``"es-ES"``, ``"fr-FR"``).
        timeout: Maximum seconds to wait for a recognition response
            before raising ``asyncio.TimeoutError``.
        retry_attempts: Number of times to retry on transient API errors
            or timeouts before giving up.
        energy_threshold: Energy level above which the recognizer
            considers audio as containing speech (arbitrary unit).
        pause_threshold: Seconds of silence marking the end of a phrase.
        phrase_threshold: Minimum seconds of speech to consider a phrase
            (padded silence before a phrase is treated as such).
        dynamic_energy_threshold: When *True*, the recognizer
            continuously adjusts the energy threshold to ambient noise.
    """

    language: str = "en-US"
    timeout: float = 5.0
    retry_attempts: int = 2
    energy_threshold: int = 300
    pause_threshold: float = 0.8
    phrase_threshold: float = 0.3
    dynamic_energy_threshold: bool = True




class STTEngine:
    """Speech-to-text engine wrapping ``speech_recognition.Recognizer``.

    Accepts raw PCM audio data (16 kHz, 16-bit, mono) and returns
    transcribed text by calling Google's free speech recognition API
    inside a thread executor.

    Can be used as an async context manager::

        async with STTEngine() as engine:
            text = await engine.transcribe(pcm_data)

    Attributes:
        config: The :class:`STTConfig` instance driving recognition
            parameters.
        recognizer: The underlying ``speech_recognition.Recognizer``
            instance.
    """

    def __init__(
        self,
        config: Optional[STTConfig] = None,
        *,
        language: Optional[str] = None,
        executor: Optional[ThreadPoolExecutor] = None,
    ) -> None:
        """Initialise the STT engine.

        Args:
            config: Full configuration object.  If *None* a default
                :class:`STTConfig` is created.
            language: Shorthand to override ``config.language`` without
                constructing a full :class:`STTConfig`.  Ignored when
                *config* is also provided and its ``language`` is meant
                to take precedence.
            executor: An optional ``ThreadPoolExecutor`` to use for
                blocking recognition calls.  When *None* a single-worker
                executor with a ``stt-`` thread name prefix is created
                automatically.
        """
        self.config = config or STTConfig()

        if language is not None and config is None:
            self.config.language = language

        self._recognizer = sr.Recognizer()
        self._configure_recognizer()

        self._executor = executor or ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="stt",
        )

        self._closed = False

        logger.info(
            "STTEngine initialised (language=%s, timeout=%s, retries=%d)",
            self.config.language,
            self.config.timeout,
            self.config.retry_attempts,
        )


    def _configure_recognizer(self) -> None:
        """Apply :attr:`config` values to the underlying Recognizer."""
        self._recognizer.energy_threshold = self.config.energy_threshold
        self._recognizer.pause_threshold = self.config.pause_threshold
        self._recognizer.phrase_threshold = self.config.phrase_threshold
        self._recognizer.dynamic_energy_threshold = (
            self.config.dynamic_energy_threshold
        )


    @staticmethod
    def _pcm_to_wav(
        pcm_data: bytes,
        sample_rate: int,
        sample_width: int,
    ) -> bytes:
        """Convert raw PCM frames to a complete WAV file in memory.

        The WAV header encodes a single channel (mono) at the given rate
        and width.  This is primarily a **validation step** -- if the
        input data is malformed the ``wave`` module will raise an error
        here rather than deeper in the recognition pipeline.

        Args:
            pcm_data: Raw PCM frame bytes.
            sample_rate: Sample rate in Hz (e.g. 16000).
            sample_width: Sample width in bytes (2 for 16-bit).

        Returns:
            Complete WAV file (header + data) as ``bytes``.

        Raises:
            wave.Error: If the PCM data cannot be packaged into a valid
                WAV stream (e.g. empty or truncated frames).
            struct.error: If *sample_width* is not supported by the
                ``wave`` module.
        """
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(sample_width)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm_data)
        return buf.getvalue()

    @staticmethod
    def _create_audio_data(
        pcm_data: bytes,
        sample_rate: int,
        sample_width: int,
    ) -> sr.AudioData:
        """Wrap raw PCM bytes in an ``sr.AudioData`` instance.

        Args:
            pcm_data: Raw PCM frame bytes.
            sample_rate: Sample rate in Hz.
            sample_width: Sample width in bytes (2 for 16-bit).

        Returns:
            An ``sr.AudioData`` object ready for ``recognize_*`` calls.
        """
        return sr.AudioData(pcm_data, sample_rate, sample_width)


    async def transcribe(
        self,
        pcm_data: bytes,
        sample_rate: int = 16000,
        sample_width: int = 2,
    ) -> str:
        """Transcribe a single chunk of PCM audio to text.

        The raw PCM data is written to a temporary WAV file, then read
        through ``sr.AudioFile`` to ensure proper audio formatting for
        Google's Speech API.  The WAV path ensures reliable FLAC encoding.

        Args:
            pcm_data: Raw PCM audio frames (16-bit, signed, little-endian,
                mono).  Same format produced by :class:`AudioCapture`.
            sample_rate: Sample rate of the PCM data in Hz (default 16000).
            sample_width: Bytes per sample, 2 for 16-bit.

        Returns:
            Transcribed text, or empty string on failure / no speech.
        """
        if not pcm_data:
            return ""

        if self._closed:
            logger.warning("STTEngine is closed — refusing transcription")
            return ""

        import tempfile, os

        wav_path = None
        try:
            wav_bytes = self._pcm_to_wav(pcm_data, sample_rate, sample_width)
        except (wave.Error, struct.error, OSError, ValueError) as exc:
            logger.error("PCM data rejected by WAV converter: %s", exc)
            return ""

        try:
            fd, wav_path = tempfile.mkstemp(suffix=".wav", prefix="vc_stt_")
            os.write(fd, wav_bytes)
            os.close(fd)

            loop = asyncio.get_running_loop()
            text = await loop.run_in_executor(
                self._executor,
                self._recognize_from_file,
                wav_path,
            )
            return text
        except Exception as exc:
            logger.exception("Transcription failed: %s", exc)
            return ""
        finally:
            if wav_path is not None:
                try:
                    os.unlink(wav_path)
                except OSError:
                    pass

    def _recognize_from_file(self, wav_path: str) -> str:
        """Read a WAV file and transcribe via Google STP.  Runs in thread."""
        try:
            with sr.AudioFile(wav_path) as source:
                audio = self._recognizer.record(source)
        except Exception as exc:
            logger.error("Failed to read WAV file for STT: %s", exc)
            return ""

        for attempt in range(1, self.config.retry_attempts + 1):
            try:
                text = self._recognizer.recognize_google(
                    audio,
                    language=self.config.language,
                )
                if text:
                    result = text.strip()
                    if result:
                        logger.debug("Transcription: %s", result[:80])
                        return result
                return ""
            except sr.UnknownValueError:
                logger.debug("No speech detected in audio segment")
                return ""
            except sr.RequestError as exc:
                logger.warning(
                    "Google STT error (attempt %d/%d): %s",
                    attempt, self.config.retry_attempts, exc,
                )
                if attempt < self.config.retry_attempts:
                    import time
                    time.sleep(1.0 * attempt)
            except Exception as exc:
                logger.exception("Unexpected STT error: %s", exc)
                return ""

        return ""


    async def close(self) -> None:
        """Shut down the thread executor and release resources.

        Once closed the engine **must not** be reused; instantiate a new
        :class:`STTEngine` instead.
        """
        if self._closed:
            return
        self._closed = True
        self._executor.shutdown(wait=True)
        logger.debug("STTEngine executor shut down")

    async def __aenter__(self) -> "STTEngine":
        return self

    async def __aexit__(
        self,
        exc_type: Optional[type],
        exc_val: Optional[BaseException],
        exc_tb: Optional[object],
    ) -> None:
        await self.close()
