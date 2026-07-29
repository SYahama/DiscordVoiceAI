"""CompanionBot — Text to Voice AI Companion.

Users type in any text channel → DeepSeek AI responds → bot speaks in VC.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from companion.config_manager import ConfigManager
from companion.llm import LLMClient
from companion.tts import TTSEngine

logger = logging.getLogger(__name__)


class CompanionBot(commands.Bot):
    """Bot that reads text messages and speaks AI responses in voice chat."""

    def __init__(self) -> None:
        self.config: ConfigManager = ConfigManager.load()

        self._llm: Optional[LLMClient] = None
        self._tts: Optional[TTSEngine] = None
        self._active_guilds: set[int] = set()

        intents = discord.Intents.default()
        intents.voice_states = True
        intents.message_content = True
        intents.guilds = True

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
        )


    async def setup_hook(self) -> None:
        self._llm = LLMClient(
            api_key=self.config.deepseek_api_key,
            base_url=self.config.get("deepseek_base_url", "https://api.deepseek.com"),
            model=self.config.get("deepseek_model", "deepseek-chat"),
        )
        self._tts = TTSEngine(
            lang=self.config.get("tts_lang", "en"),
            slow=self.config.get("tts_slow", False),
        )
        await self.load_extension("companion.voice_cog")
        logger.info("Setup complete")

    async def on_ready(self) -> None:
        try:
            synced = await self.tree.sync()
            logger.info("Ready — %s | %d guild(s) | %d cmd(s)",
                         self.user, len(self.guilds), len(synced))
        except Exception as exc:
            logger.error("Sync failed: %s", exc)

    async def close(self) -> None:
        logger.info("Shutting down...")
        for guild in self.guilds:
            vc = guild.voice_client
            if vc and vc.is_connected():
                try:
                    await vc.disconnect(force=True)
                except Exception:
                    pass
        await super().close()


    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return

        if message.guild is None or message.guild.id not in self._active_guilds:
            return

        vc = message.guild.voice_client
        if vc is None or not vc.is_connected():
            return

        text = message.content.strip()
        if not text:
            return

        if text.startswith("/"):
            return

        logger.info("[%s] %s: %s", message.guild.name, message.author.display_name, text[:100])

        try:
            response = await self._llm.chat([{"role": "user", "content": text}])
        except Exception as exc:
            logger.error("LLM error: %s", exc)
            return

        if not response or not response.strip():
            return

        if len(response) > 500:
            logger.info("AI response clipped from %d to 500 chars", len(response))
            response = response[:500].rsplit(".", 1)[0] + "."

        logger.info("AI: %s", response[:100])

        try:
            await self._tts.speak(response, vc)
        except Exception as exc:
            logger.error("TTS error: %s", exc)


    def activate_guild(self, guild_id: int) -> None:
        self._active_guilds.add(guild_id)

    def deactivate_guild(self, guild_id: int) -> None:
        self._active_guilds.discard(guild_id)

    def is_active(self, guild_id: int) -> bool:
        return guild_id in self._active_guilds

    async def speak_text(self, text: str, voice_client: discord.VoiceClient) -> None:
        """Speak text directly (for /say and /ask commands)."""
        if self._tts is None:
            return
        await self._tts.speak(text, voice_client)


    async def on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError,
    ) -> None:
        content = f"Error: {error}"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(content, ephemeral=True)
            else:
                await interaction.response.send_message(content, ephemeral=True)
        except Exception:
            pass
