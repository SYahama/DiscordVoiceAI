#!/usr/bin/env python3
"""Voice AI Companion — Entry point.

A Discord bot that captures local microphone audio, transcribes it with STT,
sends it to a DeepSeek AI model, synthesises the response via TTS, and plays
it into a Discord voice channel.

Quick start:
    1. Edit config.json — fill in your Discord bot token and DeepSeek API key
    2. pip install -r requirements.txt
    3. python main.py
"""
from __future__ import annotations

import asyncio
import logging
import sys

from companion.config_manager import ConfigManager
from companion.bot import CompanionBot


LOG_FORMAT = "%(asctime)s  %(levelname)-8s  %(name)-22s  %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    datefmt=LOG_DATE_FORMAT,
    stream=sys.stdout,
)

logging.getLogger("discord").setLevel(logging.WARNING)
logging.getLogger("aiohttp").setLevel(logging.WARNING)

logger = logging.getLogger("voice-companion")


BANNER = r"""
     __     __        __   _     ____                                          _
     \ \   / /__  ___(  ) / \   / ___|___  _ __ ___  _ __ ___   ___  ___ ___ (_)_ __
      \ \ / / _ \/ __  / / _ \ | |   / _ \| '_ ` _ \| '_ ` _ \ / _ \/ __/ __|| | '_ \
       \ V /  __/ /  / / ___ \| |__| (_) | | | | | | | | | | |  __/ (__\__ \| | | | |
        \_/ \___/_/  /_/_/   \_\\____\___/|_| |_| |_|_| |_| |_|\___|\___|___/|_|_| |_|
                                        Voice AI Companion
"""



async def main() -> None:
    """Set up and run the Voice AI Companion bot."""
    logger.info(BANNER)
    logger.info("Starting Voice AI Companion ...")

    try:
        config = ConfigManager.load()
    except ValueError as exc:
        logger.error("Configuration incomplete: %s", exc)
        _print_setup_help()
        sys.exit(1)
    except RuntimeError as exc:
        logger.error("Configuration error: %s", exc)
        _print_setup_help()
        sys.exit(1)

    bot = CompanionBot()

    if not bot.config.is_configured:
        logger.error(
            "Bot token or API key not configured. "
            "Edit config.json in the project root and fill in your tokens."
        )
        _print_setup_help()
        sys.exit(1)

    try:
        import discord

        await bot.start(config.discord_token)
    except KeyboardInterrupt:
        logger.info("Received interrupt signal. Shutting down ...")
    except discord.LoginFailure:
        logger.error(
            "Invalid Discord bot token. "
            "Check your discord_token in config.json or the DISCORD_TOKEN "
            "environment variable."
        )
        sys.exit(1)
    finally:
        if not bot.is_closed():
            await bot.close()
        logger.info("Bot shut down gracefully.")


def _print_setup_help() -> None:
    """Print instructions for configuring the bot."""
    logger.error(
        "\n"
        "  To set up the Voice AI Companion:\n"
        "  1. Open config.json in the project root.\n"
        "  2. Set discord_token to your Discord bot token\n"
        "     (from https://discord.com/developers/applications).\n"
        "  3. Set deepseek_api_key to your DeepSeek API key.\n"
        "  4. Optionally set environment variables DISCORD_TOKEN and/or\n"
        "     DEEPSEEK_API_KEY — these take precedence over config.json.\n"
        "  5. Run: python main.py\n"
    )



if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
