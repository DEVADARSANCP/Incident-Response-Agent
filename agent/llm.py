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


def _error_text(error: Exception) -> str:
    """Gemini's explanation is only in the response body: str(error) just says "Error code: 429"."""
    response = getattr(error, "response", None)
    return f"{error} {response.text if response is not None else ''}"


def _wait_seconds(error: Exception, attempt: int) -> float:
    """As long as Gemini asks ("retry in 12.3s", or "2h57m35s" when the daily quota is gone); otherwise 2, 4, 8, 16 s."""
    match = re.search(r"retry in (?:(\d+)h)?(?:(\d+)m)?([\d.]+)s", _error_text(error), flags=re.IGNORECASE)
    if not match:
        return 2.0 ** min(attempt + 1, 4)
    hours, minutes, seconds = (float(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds + 1.0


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
