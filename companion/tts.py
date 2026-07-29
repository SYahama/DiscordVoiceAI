"""Text-to-speech engine for the Discord Voice AI Companion.

Primary backend: gTTS (Google Text-to-Speech)
Planned fallback: edge-tts (Microsoft Edge TTS) for faster/better voices.

Reuses patterns from tts-bot/main.py:
  - Lines 137-149: _generate_tts() async thread wrapper
  - Lines 61-113: FFmpegPCMAudio play + after-callback cleanup
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

import discord
from gtts import gTTS

logger = logging.getLogger(__name__)


class TTSEngine:
    """Text-to-speech engine that generates and plays audio in Discord voice channels.

    Uses gTTS as the primary backend. Generates MP3 files in the system temp
    directory and automatically cleans them up after playback via an after-callback.

    Attributes:
        lang: Language code passed to gTTS (e.g., "en", "fr", "es").
        slow: Whether gTTS should speak at a slower pace.

    TODO: Integrate edge-tts as a secondary backend for lower latency and
          higher voice quality when gTTS is unavailable or too slow.
    """

    def __init__(self, lang: str = "en", slow: bool = False) -> None:
        """Initialize the TTS engine.

        Args:
            lang: Language code for gTTS (default "en").
            slow: If True, gTTS speaks at a slower pace (default False).
        """
        self._lang = lang
        self._slow = slow
        self._audio_dir = Path(tempfile.gettempdir()) / "voice-companion-tts"
        self._audio_dir.mkdir(exist_ok=True)
        self._current_voice_client: Optional[discord.VoiceClient] = None
        self._done_future: Optional[asyncio.Future[None]] = None


    @property
    def is_speaking(self) -> bool:
        """Whether the engine is currently playing audio.

        Returns:
            True if a voice client is connected and actively playing audio.
        """
        if self._current_voice_client is None:
            return False
        return self._current_voice_client.is_playing()


    async def speak(self, text: str, voice_client: discord.VoiceClient) -> None:
        """Generate TTS audio and play it on the provided voice client.

        Long text is automatically split into sentence-sized chunks
        (gTTS has a ~200 character practical limit).  Each chunk is
        generated and played sequentially.

        Args:
            text: The text to speak.  Must be non-empty after stripping.
            voice_client: An active Discord voice client to play audio on.
        """
        if voice_client is None:
            raise ValueError("voice_client cannot be None")

        text = text.strip()
        if not text:
            raise ValueError("Text cannot be empty.")

        self._current_voice_client = voice_client

        chunks = self._chunk_text(text)
        logger.info("Speaking %d chunk(s) (%d total chars)", len(chunks), len(text))

        for i, chunk in enumerate(chunks):
            if i > 0:
                await asyncio.sleep(0.3)

            if voice_client.is_playing():
                voice_client.stop()

            try:
                audio_path = await self._generate_tts(chunk)
            except Exception:
                logger.exception("TTS generation failed for chunk %d: %r", i, chunk[:80])
                continue

            loop = asyncio.get_running_loop()
            self._done_future = loop.create_future()

            try:
                source = discord.FFmpegPCMAudio(str(audio_path))
            except discord.ClientException:
                logger.exception("FFmpeg not available")
                audio_path.unlink(missing_ok=True)
                self._done_future = None
                continue

            def _after(error=None, _path=audio_path):
                self._after_playing(_path, error)

            voice_client.play(source, after=_after)

            try:
                await asyncio.wait_for(
                    asyncio.shield(self._done_future),
                    timeout=120.0,
                )
            except asyncio.TimeoutError:
                logger.warning("Playback timed out for chunk %d", i)
                voice_client.stop()

    @staticmethod
    def _chunk_text(text: str, max_chars: int = 180) -> list[str]:
        """Split text at sentence boundaries, keeping chunks under *max_chars*.

        Sentences are detected by splitting on ``. ! ?`` followed by a space
        or end-of-string.  If a single sentence exceeds *max_chars* it is
        further split at comma / semicolon boundaries, or finally by words.
        """
        import re

        sentences = re.split(r"(?<=[.!?])\s+", text)
        chunks: list[str] = []
        current = ""

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue

            if len(current) + len(sentence) + 1 <= max_chars:
                current = (current + " " + sentence).strip() if current else sentence
            else:
                if current:
                    chunks.append(current)
                    current = ""
                if len(sentence) > max_chars:
                    subs = TTSEngine._split_long_sentence(sentence, max_chars)
                    chunks.extend(subs)
                else:
                    current = sentence

        if current:
            chunks.append(current)

        return chunks or [text[:max_chars]]

    @staticmethod
    def _split_long_sentence(sentence: str, max_chars: int) -> list[str]:
        """Split a single overlong sentence at commas, then by word count."""
        import re

        parts = re.split(r"(?<=[,;:])\s+", sentence)
        result: list[str] = []
        cur = ""

        for part in parts:
            if len(cur) + len(part) + 1 <= max_chars:
                cur = (cur + " " + part).strip() if cur else part
            else:
                if cur:
                    result.append(cur)
                if len(part) > max_chars:
                    words = part.split()
                    cur = ""
                    for w in words:
                        candidate = (cur + " " + w).strip() if cur else w
                        if len(candidate) <= max_chars:
                            cur = candidate
                        else:
                            if cur:
                                result.append(cur)
                            cur = w
                else:
                    cur = part

        if cur:
            result.append(cur)
        return result or [sentence[:max_chars]]

    async def wait_until_done(self) -> asyncio.Future[None]:
        """Return a Future that resolves when the current playback finishes.

        If no playback is in progress, returns an already-resolved Future.

        Returns:
            An ``asyncio.Future`` that the caller can ``await`` to know when
            speech has finished.
        """
        if self._done_future is None or self._done_future.done():
            future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            future.set_result(None)
            return future
        return self._done_future

    def stop(self) -> None:
        """Stop any in-progress playback immediately.

        Has no effect if nothing is currently speaking.
        The temp file cleanup still occurs via the after-callback,
        and any pending ``wait_until_done`` future is cancelled.
        """
        if self._current_voice_client is not None and self._current_voice_client.is_playing():
            self._current_voice_client.stop()

        if self._done_future is not None and not self._done_future.done():
            self._done_future.cancel()
            self._done_future = None


    async def _generate_tts(self, text: str) -> Path:
        """Generate a TTS MP3 file using gTTS via an async thread wrapper.

        Reuses the exact pattern from tts-bot/main.py lines 137-149.

        The synchronous gTTS call is offloaded to a thread via
        ``asyncio.to_thread`` to avoid blocking the event loop.

        TODO (edge-tts): When edge-tts integration is added, attempt it here
        first and fall back to gTTS on failure.  The output path should remain
        an MP3 file for consistency with FFmpegPCMAudio.

        Args:
            text: Non-empty text to convert to speech.

        Returns:
            Path to the generated MP3 file.

        Raises:
            ValueError: If ``text`` is empty or whitespace-only.
        """
        text = text.strip()
        if not text:
            raise ValueError("Text cannot be empty.")

        path = self._audio_dir / f"tts-{os.urandom(8).hex()}.mp3"

        def _save() -> None:
            tts_obj = gTTS(text=text, lang=self._lang, slow=self._slow)
            tts_obj.save(str(path))

        await asyncio.to_thread(_save)
        return path

    def _after_playing(self, path: Path, error: Optional[Exception] = None) -> None:
        """After-playback callback: clean up the temp file and signal completion.

        Intended to be used as (or called from) the ``after`` argument of
        ``discord.VoiceClient.play()``.

        Args:
            path: The MP3 file to delete.
            error: An optional exception raised during playback.
        """
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Failed to remove temp audio file: %s", path)

        if error is not None:
            logger.error("Audio playback error: %s", error)

        if self._done_future is not None and not self._done_future.done():
            self._done_future.set_result(None)
