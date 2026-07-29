"""Voice companion cog — slash commands for the Text-to-Voice AI Companion."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Optional

import discord
from discord import app_commands
from discord.ext import commands

if TYPE_CHECKING:
    from companion.bot import CompanionBot

logger = logging.getLogger(__name__)


class VoiceCompanionCog(commands.Cog, name="Voice Companion"):
    """Slash commands for text → AI → voice."""

    def __init__(self, bot: "CompanionBot") -> None:
        self.bot = bot

    @app_commands.command(name="join", description="Join your voice channel")
    async def join(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return
        if not interaction.user.voice or not interaction.user.voice.channel:
            await interaction.response.send_message("Join a VC first.", ephemeral=True)
            return

        target = interaction.user.voice.channel
        vc = interaction.guild.voice_client

        await interaction.response.defer(ephemeral=True)

        try:
            if vc is None:
                await target.connect(self_deaf=False)
            elif vc.channel != target:
                await vc.move_to(target)
            else:
                await interaction.followup.send("Already in your VC.", ephemeral=True)
                return
        except Exception as exc:
            await interaction.followup.send(f"Failed: {exc}", ephemeral=True)
            return

        self.bot.activate_guild(interaction.guild.id)
        await interaction.followup.send(
            f"Joined **{target.name}**! Type in any channel and I'll respond in VC. "
            "Use **/stop** to pause, **/leave** to disconnect.",
            ephemeral=True,
        )

    @app_commands.command(name="leave", description="Leave voice and stop listening")
    async def leave(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return

        vc = interaction.guild.voice_client
        if vc is None or not vc.is_connected():
            await interaction.response.send_message("Not in VC.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        self.bot.deactivate_guild(interaction.guild.id)

        try:
            await vc.disconnect()
        except Exception:
            pass

        await interaction.followup.send("Left VC.", ephemeral=True)

    @app_commands.command(name="listen", description="Start responding to text messages in VC")
    async def listen(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return

        vc = interaction.guild.voice_client
        if vc is None or not vc.is_connected():
            await interaction.response.send_message("Use **/join** first.", ephemeral=True)
            return

        self.bot.activate_guild(interaction.guild.id)
        await interaction.response.send_message(
            "Now listening! Type in any text channel and I'll respond in VC.",
            ephemeral=True,
        )

    @app_commands.command(name="stop", description="Stop responding to text messages")
    async def stop(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return

        self.bot.deactivate_guild(interaction.guild.id)
        await interaction.response.send_message("Stopped listening.", ephemeral=True)

    @app_commands.command(name="say", description="Make the bot speak a message in VC (no AI)")
    async def say(self, interaction: discord.Interaction, message: str) -> None:
        """Speak *message* directly in VC.  No AI processing — just TTS."""
        if interaction.guild is None:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return

        vc = interaction.guild.voice_client
        if vc is None or not vc.is_connected():
            await interaction.response.send_message("Use **/join** first.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        try:
            await self.bot.speak_text(message, vc)
            await interaction.followup.send("Done.", ephemeral=True)
        except Exception as exc:
            await interaction.followup.send(f"Failed: {exc}", ephemeral=True)

    @app_commands.command(name="ask", description="Ask the AI a question, response spoken in VC")
    async def ask(self, interaction: discord.Interaction, question: str) -> None:
        """Send *question* to the AI and speak the answer in VC."""
        if interaction.guild is None:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return

        vc = interaction.guild.voice_client
        if vc is None or not vc.is_connected():
            await interaction.response.send_message("Use **/join** first.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        try:
            response = await self.bot._llm.chat([{"role": "user", "content": question}])
        except Exception as exc:
            await interaction.followup.send(f"AI error: {exc}", ephemeral=True)
            return

        if not response or not response.strip():
            await interaction.followup.send("AI gave no response.", ephemeral=True)
            return

        try:
            await self.bot.speak_text(response, vc)
        except Exception as exc:
            await interaction.followup.send(f"TTS error: {exc}", ephemeral=True)
            return

        await interaction.followup.send(
            f"Speaking: {response[:100]}{'...' if len(response) > 100 else ''}",
            ephemeral=True,
        )


async def setup(bot: "CompanionBot") -> None:
    await bot.add_cog(VoiceCompanionCog(bot))
