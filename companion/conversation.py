"""Central orchestrator for voice conversation.

Manages the state machine and pipeline for:

    Local mic -> STT -> DeepSeek AI -> TTS -> Discord VC

The :class:`ConversationManager` wires together the four engine components
(``AudioCapture``, ``STTEngine``, ``LLMClient``, ``TTSEngine``) and runs a
background asyncio task per guild.  When ``AudioCapture`` detects a complete
utterance, the manager queues the PCM data and processes it through the
transcription / LLM / TTS pipeline in the background task.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from typing import Protocol

from companion.llm import LLMClient
from companion.stt import STTEngine
from companion.tts import TTSEngine


class _AudioSource(Protocol):
    """Any object with set_on_utterance / start_capture / stop_capture."""

    def set_on_utterance(self, callback) -> None: ...
    async def start_capture(self) -> None: ...
    async def stop_capture(self) -> None: ...

logger = logging.getLogger(__name__)


class ConversationManager:
    """Central orchestrator for voice conversation.

    State machine::

        IDLE --> LISTENING --> TRANSCRIBING --> THINKING --> SPEAKING --> LISTENING
          ^                                                           |
          +-----------------------------------------------------------+
          |  (stop or error recovery resets to IDLE)
          +--- IDLE

    The conversation loop runs as a background ``asyncio.Task`` per guild.
    ``AudioCapture`` calls :meth:`process_utterance` when speech is detected;
    the manager queues the audio, transcribes it, sends the text to the LLM,
    and speaks the response into the Discord voice channel.

    Parameters
    ----------
    stt_engine :
        Speech-to-text engine instance.
    llm_client :
        LLM (DeepSeek) client instance.
    tts_engine :
        Text-to-speech engine instance.
    audio_capture :
        Microphone capture / VAD instance.
    cooldown :
        Seconds to wait after speaking before listening again (default 1.0).
    max_history :
        Maximum number of messages retained in the LLM conversation history
        (default 20).
    """

    IDLE = "IDLE"
    LISTENING = "LISTENING"
    TRANSCRIBING = "TRANSCRIBING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"

    def __init__(
        self,
        stt_engine: STTEngine,
        llm_client: LLMClient,
        tts_engine: TTSEngine,
        audio_capture: _AudioSource,
        *,
        cooldown: float = 1.0,
        max_history: int = 20,
    ) -> None:
        self._stt = stt_engine
        self._llm = llm_client
        self._tts = tts_engine
        self._capture = audio_capture
        self._cooldown = cooldown
        self._max_history = max_history

        self._guilds: dict[int, dict[str, Any]] = {}

        logger.info(
            "ConversationManager initialised (cooldown=%s, max_history=%s)",
            cooldown,
            max_history,
        )


    def _guild_state(self, guild_id: int) -> dict[str, Any]:
        """Return (creating if needed) the state dict for *guild_id*."""
        if guild_id not in self._guilds:
            self._guilds[guild_id] = {
                "state": self.IDLE,
                "voice_client": None,
                "queue": asyncio.Queue(),
                "task": None,
            }
        return self._guilds[guild_id]

    def _set_state(self, guild_id: int, new_state: str) -> None:
        """Transition the guild's state machine and log the change."""
        gs = self._guild_state(guild_id)
        old_state = gs["state"]
        if old_state == new_state:
            return
        gs["state"] = new_state
        logger.info(
            "[Guild %d] State: %s -> %s",
            guild_id,
            old_state,
            new_state,
        )


    async def start(self, guild_id: int, voice_client) -> None:
        """Begin the conversation loop for a guild.

        Wires the utterance callback on ``AudioCapture``, starts audio
        capture, and launches the background processing task.

        Args:
            guild_id: Discord guild (server) ID.
            voice_client: An active ``discord.VoiceClient`` connected to a
                voice channel.

        Raises:
            RuntimeError: If the conversation is already running for this guild.
            Exception: Propagates any error from ``AudioCapture.start_capture``.
        """
        gs = self._guild_state(guild_id)

        if gs["state"] != self.IDLE:
            raise RuntimeError(
                f"[Guild {guild_id}] Cannot start — already in state {gs['state']}"
            )

        gs["voice_client"] = voice_client

        self._capture.set_on_utterance(
            lambda pcm_data: self.process_utterance(guild_id, pcm_data)
        )

        try:
            await self._capture.start_capture()
        except Exception:
            logger.exception("[Guild %d] Failed to start audio capture", guild_id)
            gs["state"] = self.IDLE
            raise

        gs["queue"] = asyncio.Queue()

        gs["task"] = asyncio.create_task(self._conversation_loop(guild_id))

        self._set_state(guild_id, self.LISTENING)
        logger.info("[Guild %d] Conversation started", guild_id)

    async def stop(self) -> None:
        """Stop all conversations and clean up resources.

        Cancels all background tasks, stops audio capture, resets every
        guild's state to ``IDLE``, and clears the guild registry.
        Safe to call multiple times.
        """
        logger.info("Stopping all conversations ...")

        try:
            await self._capture.stop_capture()
        except Exception:
            logger.exception("Error stopping audio capture")

        for guild_id, gs in list(self._guilds.items()):
            task: Optional[asyncio.Task] = gs.get("task")
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    logger.exception(
                        "[Guild %d] Error waiting for task cancellation", guild_id
                    )

            gs["state"] = self.IDLE
            logger.info("[Guild %d] Conversation stopped", guild_id)

        self._guilds.clear()
        logger.info("All conversations stopped")

    async def reset_context(self) -> None:
        """Clear the conversation history for the LLM.

        This resets the LLM client's internal history.  The next utterance
        will start a fresh conversation with no prior context.
        """
        self._llm.clear_history()
        logger.info("Conversation context reset")

    def process_utterance(self, guild_id: int, pcm_data: bytes) -> None:
        """Queue PCM data for processing (called from ``AudioCapture`` callback).

        This method is **synchronous** — it is designed to be called from the
        ``AudioCapture`` utterance callback, which dispatches via
        ``loop.call_soon_threadsafe``.  It pushes the audio data into the
        guild's ``asyncio.Queue``, and the background conversation loop picks
        it up for the STT/LLM/TTS pipeline.

        Args:
            guild_id: Discord guild ID the utterance belongs to.
            pcm_data: Raw 16-bit mono PCM audio bytes.
        """
        gs = self._guild_state(guild_id)

        if gs["state"] != self.LISTENING:
            logger.debug(
                "[Guild %d] Ignoring utterance — state is %s (expected %s)",
                guild_id,
                gs["state"],
                self.LISTENING,
            )
            return

        try:
            gs["queue"].put_nowait(pcm_data)
        except Exception:
            logger.exception("[Guild %d] Failed to queue utterance", guild_id)


    @property
    def state(self) -> str:
        """Current state for the primary (first) guild, or ``IDLE`` if none."""
        if self._guilds:
            return next(iter(self._guilds.values()))["state"]
        return self.IDLE

    @property
    def history(self) -> list[dict]:
        """Read-only view of the LLM client's conversation history."""
        return self._llm.history


    async def _conversation_loop(self, guild_id: int) -> None:
        """Background task: wait for utterances and process them.

        Each iteration follows the state machine:

        1. **LISTENING** — wait for PCM data from the queue.
        2. **TRANSCRIBING** — call ``STTEngine.transcribe()``.
        3. If transcription is empty, skip and return to LISTENING.
        4. **THINKING** — call ``LLMClient.chat()`` with the transcribed text.
        5. If response is empty, skip and return to LISTENING.
        6. **SPEAKING** — call ``TTSEngine.speak()`` and wait for completion.
        7. Apply cooldown sleep.
        8. Return to LISTENING.

        If **any** step raises an exception, the error is logged and the loop
        gracefully returns to LISTENING (unrecoverable errors re-raise).
        """
        gs = self._guild_state(guild_id)
        voice_client = gs["voice_client"]
        queue = gs["queue"]

        logger.info("[Guild %d] Conversation loop started", guild_id)

        try:
            while True:
                pcm_data = await queue.get()

                self._set_state(guild_id, self.TRANSCRIBING)
                text: str = ""
                try:
                    text = await self._stt.transcribe(pcm_data)
                except Exception:
                    logger.exception(
                        "[Guild %d] STT transcription failed", guild_id
                    )
                    self._set_state(guild_id, self.LISTENING)
                    continue

                if not text or not text.strip():
                    logger.debug(
                        "[Guild %d] STT returned empty text — skipping", guild_id
                    )
                    self._set_state(guild_id, self.LISTENING)
                    continue

                logger.info(
                    "[Guild %d] Transcribed (%d chars): %s",
                    guild_id,
                    len(text),
                    text[:120],
                )

                self._set_state(guild_id, self.THINKING)
                user_msg = {"role": "user", "content": text}

                response: str = ""
                try:
                    response = await self._llm.chat([user_msg])
                except Exception:
                    logger.exception(
                        "[Guild %d] LLM chat request failed", guild_id
                    )
                    self._set_state(guild_id, self.LISTENING)
                    continue

                if not response or not response.strip():
                    logger.debug(
                        "[Guild %d] LLM returned empty response — skipping",
                        guild_id,
                    )
                    self._set_state(guild_id, self.LISTENING)
                    continue

                logger.info(
                    "[Guild %d] Response (%d chars): %s",
                    guild_id,
                    len(response),
                    response[:120],
                )

                self._set_state(guild_id, self.SPEAKING)

                try:
                    await self._tts.speak(response, voice_client)
                except Exception:
                    logger.exception(
                        "[Guild %d] TTS speak failed", guild_id
                    )
                    self._set_state(guild_id, self.LISTENING)
                    continue

                try:
                    await self._tts.wait_until_done()
                except Exception:
                    logger.exception(
                        "[Guild %d] Error waiting for TTS playback", guild_id
                    )

                if self._cooldown > 0:
                    await asyncio.sleep(self._cooldown)

                self._set_state(guild_id, self.LISTENING)

        except asyncio.CancelledError:
            logger.info("[Guild %d] Conversation loop cancelled", guild_id)
            gs = self._guild_state(guild_id)
            gs["state"] = self.IDLE
            raise
        except Exception:
            logger.exception(
                "[Guild %d] Fatal error in conversation loop", guild_id
            )
            gs = self._guild_state(guild_id)
            gs["state"] = self.IDLE
            raise


    async def close(self) -> None:
        """Full cleanup: stop conversations and release all resources.

        Called during bot shutdown.  This is idempotent — safe to call
        multiple times.
        """
        await self.stop()
        logger.info("ConversationManager closed")
