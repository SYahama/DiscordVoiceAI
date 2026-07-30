"""Configuration loading, validation, and defaults for the Voice AI Companion.

Loads settings from ``config.json`` and ``.env``, validates required tokens,
and provides attribute-style access with sensible defaults.

Pattern reused from *resonance-bot/config/config.py*:
  - Singleton via ``_instance`` / ``load()`` classmethod
  - ``is_configured`` property
  - ``.env`` integration via ``python-dotenv``
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


_PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
_CONFIG_PATH: Path = _PROJECT_ROOT / "config.json"
_ENV_PATH: Path = _PROJECT_ROOT / ".env"


_DEFAULTS: dict[str, Any] = {
    "api_provider": "deepseek",
    "ai_model": "auto",
    "ai_base_url": "auto",
    "deepseek_model": "deepseek-chat",
    "deepseek_base_url": "https://api.deepseek.com",
    "openai_model": "gpt-4o",
    "openai_base_url": "https://api.openai.com/v1",
    "stt_language": "en-US",
    "tts_lang": "en",
    "tts_slow": False,
    "energy_threshold": 500,
    "silence_timeout": 1.2,
    "max_utterance_duration": 30.0,
    "cooldown_seconds": 1.0,
    "log_level": "INFO",
}

_PLACEHOLDER_TOKENS: set[str] = {
    "YOUR_BOT_TOKEN_HERE",
    "YOUR_API_KEY_HERE",
    "YOUR_DEEPSEEK_API_KEY_HERE",
    "YOUR_OPENAI_API_KEY_HERE",
    "your-bot-token-here",
    "your-api-key-here",
    "",
}

_ENV_KEY_MAP: dict[str, str] = {
    "DISCORD_TOKEN": "discord_token",
    "AI_PROVIDER": "api_provider",
    "AI_MODEL": "ai_model",
}

# Provider → (default_model, default_base_url)
_PROVIDER_CONFIG: dict[str, tuple[str, str]] = {
    "deepseek": ("deepseek-chat", "https://api.deepseek.com"),
    "openai": ("gpt-4o", "https://api.openai.com/v1"),
}


class ConfigManager:
    """Application-level configuration for the Voice AI Companion.

    Usage::

        config = ConfigManager.load()
        token = config.discord_token
        model = config.deepseek_model       # __getattr__ fallback
        cooldown = config.get("cooldown_seconds", 1.0)
    """

    _instance: Optional[ConfigManager] = None

    def __init__(self) -> None:
        self._config: dict[str, Any] = {}


    @classmethod
    def load(cls) -> ConfigManager:
        """Load and validate configuration, returning a shared singleton.

        On first call:

        1. Loads ``.env`` via ``python-dotenv`` (silently skipped if absent).
        2. Reads and parses ``config.json`` from the project root.
        3. Merges:  **defaults** → **config.json** → **environment variables**
           (later sources win).
        4. Validates that required fields are present and not placeholder
           values.

        Returns
        -------
        ConfigManager
            The singleton instance.

        Raises
        ------
        RuntimeError
            If ``config.json`` is missing or contains invalid JSON.
        ValueError
            If ``discord_token`` or ``deepseek_api_key`` is missing, empty,
            or still set to the example placeholder.
        """
        if cls._instance is not None:
            return cls._instance

        instance = cls()

        if _ENV_PATH.exists():
            load_dotenv(_ENV_PATH)
            logger.info("Loaded environment from %s", _ENV_PATH)
        else:
            logger.info("No .env file at %s — relying on config.json", _ENV_PATH)

        config: dict[str, Any] = dict(_DEFAULTS)

        if not _CONFIG_PATH.exists():
            raise RuntimeError(
                f"Configuration file not found: {_CONFIG_PATH}\n"
                f"Copy the project's config.json and fill in your tokens."
            )

        try:
            with open(_CONFIG_PATH, "r", encoding="utf-8") as fh:
                file_config: dict[str, Any] = json.load(fh)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Invalid JSON in {_CONFIG_PATH}: {exc}"
            ) from exc
        except OSError as exc:
            raise RuntimeError(
                f"Unable to read {_CONFIG_PATH}: {exc}"
            ) from exc

        if not isinstance(file_config, dict):
            raise RuntimeError(
                f"Config file {_CONFIG_PATH} must contain a JSON object, "
                f"got {type(file_config).__name__}"
            )

        config.update(file_config)

        for env_name, cfg_key in _ENV_KEY_MAP.items():
            value = os.getenv(env_name)
            if value is not None:
                config[cfg_key] = value
                logger.debug("Overrode config key %r from env var %s", cfg_key, env_name)

        instance._config = config

        instance._validate()

        cls._instance = instance
        logger.info(
            "ConfigManager loaded — %d key(s), configured=%s",
            len(config),
            instance.is_configured,
        )
        return cls._instance


    def _validate(self) -> None:
        """Raise ``ValueError`` if required tokens are missing or placeholders."""
        missing: list[str] = []

        for key in ("discord_token", "ai_api_key"):
            value = self._config.get(key, "") or self._config.get("deepseek_api_key", "")
            if not value or value.strip() in _PLACEHOLDER_TOKENS:
                missing.append("ai_api_key" if key == "ai_api_key" else key)

        if missing:
            raise ValueError(
                f"Missing or placeholder value(s) for required configuration "
                f"field(s): {', '.join(missing)}.\n"
                f"Set them in config.json or provide them via the "
                f"corresponding environment variable."
            )

    @property
    def api_provider(self) -> str:
        """The AI provider: ``"deepseek"`` or ``"openai"``."""
        return self._config.get("api_provider", "deepseek")

    @property
    def ai_api_key(self) -> str:
        """The AI API key (works for both DeepSeek and OpenAI).

        Checks in order: ai_api_key from config, deepseek_api_key from config,
        openai_api_key from config, then AI_API_KEY env var as last resort.
        OPENAI_API_KEY / DEEPSEEK_API_KEY env vars are deliberately NOT used
        to avoid conflicts with other tools (Claude Code, etc.).
        """
        from_file = (
            self._config.get("ai_api_key", "")
            or self._config.get("deepseek_api_key", "")
            or self._config.get("openai_api_key", "")
        )
        if from_file and from_file.strip() not in _PLACEHOLDER_TOKENS:
            return from_file
        return os.getenv("AI_API_KEY", "")

    @property
    def deepseek_api_key(self) -> str:
        """Backwards-compat alias for ``ai_api_key``."""
        return self.ai_api_key

    @property
    def discord_token(self) -> str:
        """The Discord bot token."""
        return self._config.get("discord_token", "")

    @property
    def ai_model(self) -> str:
        """Resolved model name based on provider."""
        explicit = self._config.get("ai_model", "auto")
        if explicit and explicit != "auto":
            return explicit
        provider = self.api_provider
        default_model, _ = _PROVIDER_CONFIG.get(provider, _PROVIDER_CONFIG["deepseek"])
        return self._config.get(f"{provider}_model", default_model)

    @property
    def ai_base_url(self) -> str:
        """Resolved base URL based on provider."""
        explicit = self._config.get("ai_base_url", "auto")
        if explicit and explicit != "auto":
            return explicit
        provider = self.api_provider
        _, default_url = _PROVIDER_CONFIG.get(provider, _PROVIDER_CONFIG["deepseek"])
        return self._config.get(f"{provider}_base_url", default_url)

    @property
    def is_configured(self) -> bool:
        """``True`` when both required tokens are set and non-placeholder."""
        token = self._config.get("discord_token", "")
        api_key = self.ai_api_key
        return (
            bool(token)
            and token.strip() not in _PLACEHOLDER_TOKENS
            and bool(api_key)
            and api_key.strip() not in _PLACEHOLDER_TOKENS
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self._config.get(key, default)

    def __getattr__(self, name: str) -> Any:
        try:
            return self._config[name]
        except KeyError:
            raise AttributeError(
                f"'{type(self).__name__}' object has no attribute '{name}'"
            ) from None

    def __repr__(self) -> str:
        cls_name = type(self).__name__
        token = self._config.get("discord_token", "")
        api_key = self.ai_api_key
        token_show = f"{token[:8]}...{token[-4:]}" if len(token) > 12 else "not-set"
        key_show = f"{api_key[:8]}...{api_key[-4:]}" if len(api_key) > 12 else "not-set"
        return (
            f"<{cls_name} discord_token={token_show} "
            f"api_key={key_show} provider={self.api_provider} "
            f"configured={self.is_configured}>"
        )
