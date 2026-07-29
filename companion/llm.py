"""DeepSeek API client for the voice companion bot.

Uses the OpenAI SDK configured for the DeepSeek API endpoint.
Handles conversation history, rate limiting, streaming, and error recovery.
"""

from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator

from openai import AsyncOpenAI
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    RateLimitError,
)

from companion import prompts

logger = logging.getLogger(__name__)


class LLMClient:
    """Client for the DeepSeek chat API, wrapping the OpenAI SDK.

    Provides both standard and streaming completion methods with
    automatic conversation history management and context-window trimming.

    Parameters
    ----------
    api_key : str
        DeepSeek API key.
    base_url : str
        Base URL for the DeepSeek API. Defaults to ``https://api.deepseek.com``.
    model : str
        Model identifier to use. Defaults to ``deepseek-chat``.
    temperature : float
        Sampling temperature (0.0 -- 2.0). Defaults to 0.7.
    max_tokens : int
        Maximum tokens in the generated response. Defaults to 1024.
    max_history : int
        Maximum number of messages retained in the conversation history.
        Defaults to 20.
    context_window : int
        Maximum total tokens allowed in a single request (prompt + response).
        Used when trimming history. Defaults to 4096.
    max_retries : int
        Maximum number of retries on rate-limit errors. Defaults to 3.
    retry_delay : float
        Base delay in seconds between retries (doubles each attempt).
        Defaults to 2.0.
    request_timeout : float
        Timeout in seconds for API requests. Defaults to 30.0.
    """

    _CHARS_PER_TOKEN: int = 4
    _TOKEN_SAFETY_MARGIN: int = 100

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        temperature: float = 0.7,
        max_tokens: int = 1024,
        max_history: int = 20,
        context_window: int = 4096,
        max_retries: int = 3,
        retry_delay: float = 2.0,
        request_timeout: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._max_history = max_history
        self._context_window = context_window
        self._max_retries = max_retries
        self._retry_delay = retry_delay
        self._request_timeout = request_timeout

        self._client = AsyncOpenAI(
            api_key=self._api_key,
            base_url=self._base_url,
        )

        self._history: list[dict] = []

        logger.info(
            "LLMClient initialized (model=%s, base_url=%s, temperature=%s, "
            "max_tokens=%s, max_history=%s, context_window=%s)",
            self._model,
            self._base_url,
            self._temperature,
            self._max_tokens,
            self._max_history,
            self._context_window,
        )


    async def chat(self, messages: list[dict] | None = None) -> str:
        """Send a conversation turn to DeepSeek and return the response text.

        The provided ``messages`` are appended to the retained history.
        The history is automatically trimmed to fit the context window before
        the request is sent.

        Parameters
        ----------
        messages : list[dict] | None
            The latest turn messages (typically ``{"role": "user", "content": ...}``).
            If ``None``, only the current history (including the system prompt)
            is sent.

        Returns
        -------
        str
            The content of the assistant's reply.

        Raises
        ------
        RuntimeError
            If authentication fails (401) or the API returns a non-retryable
            error after exhausting retries.
        asyncio.TimeoutError
            If the request exceeds the configured timeout.
        """
        full_messages = self._build_messages(messages)

        last_exception: Exception | None = None
        delay = self._retry_delay

        for attempt in range(1, self._max_retries + 2):
            try:
                response = await self._client.chat.completions.create(
                    model=self._model,
                    messages=full_messages,
                    temperature=self._temperature,
                    max_tokens=self._max_tokens,
                    timeout=self._request_timeout,
                )
            except RateLimitError as exc:
                last_exception = exc
                if attempt > self._max_retries:
                    logger.error("Rate limit retries exhausted after %d attempts", attempt)
                    raise RuntimeError(
                        "DeepSeek API rate limit exceeded. Retries exhausted."
                    ) from exc
                logger.warning(
                    "Rate limited (attempt %d/%d). Retrying in %.1fs ...",
                    attempt,
                    self._max_retries,
                    delay,
                )
                await asyncio.sleep(delay)
                delay *= 2.0
                continue
            except APITimeoutError as exc:
                last_exception = exc
                logger.error("Request timed out after %.1fs", self._request_timeout)
                raise asyncio.TimeoutError(
                    f"DeepSeek API request timed out after {self._request_timeout}s"
                ) from exc
            except APIConnectionError as exc:
                last_exception = exc
                logger.error("Connection error: %s", exc)
                raise RuntimeError(f"Could not connect to DeepSeek API: {exc}") from exc
            except APIStatusError as exc:
                last_exception = exc
                if exc.status_code == 401:
                    logger.critical("Authentication failed (401) — check DEEPSEEK_API_KEY")
                    raise RuntimeError(
                        "DeepSeek API authentication failed. "
                        "Verify your API key is correct and has not expired."
                    ) from exc
                logger.error("API error (status=%s): %s", exc.status_code, exc)
                raise RuntimeError(
                    f"DeepSeek API returned status {exc.status_code}: {exc.message}"
                ) from exc
            else:
                choice = response.choices[0]
                content = choice.message.content or ""
                self._append_to_history(
                    {"role": "user", "content": messages[-1]["content"]}
                    if messages
                    else None,
                    {"role": "assistant", "content": content},
                )
                logger.debug(
                    "Chat response received (finish_reason=%s, tokens=%s)",
                    choice.finish_reason,
                    getattr(response.usage, "total_tokens", "N/A"),
                )
                return content

        raise RuntimeError(
            f"Chat request failed after {self._max_retries + 1} attempts. "
            f"Last error: {last_exception}"
        )

    async def chat_stream(
        self,
        messages: list[dict] | None = None,
    ) -> AsyncIterator[str]:
        """Stream a response from DeepSeek for lower latency.

        Yields content chunks as they arrive.  On completion the full
        response is appended to the conversation history automatically.

        Parameters
        ----------
        messages : list[dict] | None
            The latest turn messages.  If ``None`` only history is sent.

        Yields
        ------
        str
            Partial response content from the stream.

        Raises
        ------
        RuntimeError
            On non-retryable API errors (auth, unreachable, etc.).
        asyncio.TimeoutError
            If the request exceeds the configured timeout.
        """
        full_messages = self._build_messages(messages)

        last_exception: Exception | None = None
        delay = self._retry_delay
        collected: list[str] = []

        for attempt in range(1, self._max_retries + 2):
            try:
                stream = await self._client.chat.completions.create(
                    model=self._model,
                    messages=full_messages,
                    temperature=self._temperature,
                    max_tokens=self._max_tokens,
                    timeout=self._request_timeout,
                    stream=True,
                )
            except RateLimitError as exc:
                last_exception = exc
                if attempt > self._max_retries:
                    logger.error("Stream rate-limit retries exhausted after %d attempts", attempt)
                    raise RuntimeError(
                        "DeepSeek API rate limit exceeded. Retries exhausted."
                    ) from exc
                logger.warning(
                    "Rate limited during stream (attempt %d/%d). Retrying in %.1fs ...",
                    attempt,
                    self._max_retries,
                    delay,
                )
                await asyncio.sleep(delay)
                delay *= 2.0
                continue
            except APITimeoutError as exc:
                logger.error("Stream request timed out after %.1fs", self._request_timeout)
                raise asyncio.TimeoutError(
                    f"DeepSeek API stream timed out after {self._request_timeout}s"
                ) from exc
            except APIConnectionError as exc:
                logger.error("Stream connection error: %s", exc)
                raise RuntimeError(f"Could not connect to DeepSeek API: {exc}") from exc
            except APIStatusError as exc:
                if exc.status_code == 401:
                    logger.critical("Authentication failed (401) during stream")
                    raise RuntimeError(
                        "DeepSeek API authentication failed. "
                        "Verify your API key is correct and has not expired."
                    ) from exc
                logger.error("Stream API error (status=%s): %s", exc.status_code, exc)
                raise RuntimeError(
                    f"DeepSeek API returned status {exc.status_code}: {exc.message}"
                ) from exc
            else:
                async for chunk in stream:
                    delta = chunk.choices[0].delta if chunk.choices else None
                    if delta and delta.content:
                        collected.append(delta.content)
                        yield delta.content

                full_text = "".join(collected)
                self._append_to_history(
                    {"role": "user", "content": messages[-1]["content"]}
                    if messages
                    else None,
                    {"role": "assistant", "content": full_text},
                )
                logger.debug("Stream completed (%d chunks, ~%d chars)", len(collected), len(full_text))
                return

        raise RuntimeError(
            f"Chat stream failed after {self._max_retries + 1} attempts. "
            f"Last error: {last_exception}"
        )


    @property
    def history(self) -> list[dict]:
        """Read-only view of the current conversation history."""
        return list(self._history)

    def clear_history(self) -> None:
        """Reset the conversation history."""
        self._history.clear()
        logger.debug("Conversation history cleared")

    def _build_messages(self, turn: list[dict] | None) -> list[dict]:
        """Assemble the full message list sent to the API.

        Structure: system prompt + retained history + current turn.
        The list is trimmed to fit ``context_window`` before being returned.
        """
        system_msg = self.system_message
        history = list(self._history)

        if turn:
            messages = [system_msg, *history, *turn]
        else:
            messages = [system_msg, *history]

        return self._trim_context(messages)

    def _append_to_history(
        self,
        user_msg: dict | None,
        assistant_msg: dict,
    ) -> None:
        """Append a turn to the conversation history and enforce the max length."""
        if user_msg is not None:
            self._history.append(user_msg)
        self._history.append(assistant_msg)

        if len(self._history) > self._max_history * 2:
            excess = len(self._history) - self._max_history * 2
            self._history = self._history[excess:]
            logger.debug("Trimmed %d messages from history (max_history=%d)", excess, self._max_history)


    @property
    def system_message(self) -> dict:
        """Return the system message dict from the prompts module."""
        return {"role": "system", "content": prompts.SYSTEM_PROMPT}

    def _count_tokens(self, text: str) -> int:
        """Estimate the token count of *text*.

        Uses a simple character-based heuristic (≈4 chars/token) since
        this is a voice application where responses are typically short
        and the exact count is not critical.

        Parameters
        ----------
        text : str
            The text to estimate.

        Returns
        -------
        int
            Estimated token count (always ≥ 1 for non-empty text).
        """
        if not text:
            return 0
        return max(1, len(text) // self._CHARS_PER_TOKEN)

    def _message_token_count(self, message: dict) -> int:
        """Estimate the number of tokens a single message consumes.

        Includes an overhead for the message's role and structural framing
        (roughly 4 tokens per message beyond content).
        """
        content = message.get("content", "")
        return self._count_tokens(content) + 4

    def _trim_context(self, messages: list[dict]) -> list[dict]:
        """Trim *messages* to stay within the configured context window.

        The system message is always retained.  Older history entries are
        dropped first.  If even the system message plus a single turn
        exceed the window, the user turn is truncated.

        Parameters
        ----------
        messages : list[dict]
            The full message list (system + history + current turn).

        Returns
        -------
        list[dict]
            A copy of the message list trimmed to fit.
        """
        budget = (
            self._context_window
            - self._max_tokens
            - self._TOKEN_SAFETY_MARGIN
        )

        system = messages[0] if messages and messages[0]["role"] == "system" else None
        rest = messages[1:] if system else list(messages)

        kept: list[dict] = []
        used = 0

        if system:
            used += self._message_token_count(system)

        for msg in reversed(rest):
            cost = self._message_token_count(msg)
            if used + cost > budget:
                if not kept:
                    logger.warning(
                        "Single message exceeds context budget; truncating content"
                    )
                    max_chars = budget * self._CHARS_PER_TOKEN
                    truncated = msg.copy()
                    truncated["content"] = msg.get("content", "")[:max_chars]
                    kept.insert(0, truncated)
                break
            used += cost
            kept.insert(0, msg)

        result = ([system] if system else []) + kept

        if len(result) < len(messages):
            logger.debug(
                "Trimmed %d messages from context (used ~%d/%d tokens)",
                len(messages) - len(result),
                used,
                budget,
            )

        return result
