"""Thin wrapper around the Gemini API: client set-up, retries and one chat call."""
import re
import time
from functools import lru_cache

from openai import APIConnectionError, InternalServerError, OpenAI, RateLimitError

from agent import config


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    return OpenAI(api_key=config.get_api_key(), base_url=config.GEMINI_BASE_URL, max_retries=0,
                  timeout=config.CALL_TIMEOUT)


def _wait_seconds(error: Exception, attempt: int) -> float:
    """Gemini's rate-limit errors often say "retry in 12.3s"; otherwise back off 2, 4, 8, 16 seconds."""
    match = re.search(r"retry in ([\d.]+)\s*s", str(error), flags=re.IGNORECASE)
    return min(float(match.group(1)) + 1.0 if match else 2.0 ** min(attempt + 1, 4), 65.0)


def chat(messages: list, tools: list | None = None, on_retry=None, **options):
    """One model call. Retries only what a retry can fix: rate limits, server errors and dropped connections."""
    started, attempt = time.time(), 0
    if tools:
        options["tools"] = tools
    while True:
        try:
            return get_client().chat.completions.create(
                model=config.CHAT_MODEL, messages=messages, temperature=config.TEMPERATURE, **options)
        except (RateLimitError, InternalServerError, APIConnectionError) as error:
            wait = _wait_seconds(error, attempt)
            if time.time() - started + wait > config.RETRY_FOR:
                raise
            if on_retry:
                on_retry(f"{type(error).__name__}: {str(error)[:150]}", wait)
            time.sleep(wait)
            attempt += 1
