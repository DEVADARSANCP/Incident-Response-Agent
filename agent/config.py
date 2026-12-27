"""Central settings for the agent: paths, model and limits live here and nowhere else."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
SERVER_MODULE = "server"           # python -m server
TRACES_DIR = ROOT_DIR / "traces"   # one JSON file per conversation, git-ignored

# --- Gemini, called through its OpenAI-compatible endpoint ---
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
load_dotenv(ROOT_DIR / ".env")
CHAT_MODEL = os.getenv("CHAT_MODEL") or "gemini-3.5-flash-lite"
TEMPERATURE = 0.0            # as repeatable as the model allows
CALL_TIMEOUT = 30            # seconds for one attempt; a normal call takes 2 to 10
RETRY_FOR = 240              # seconds to keep retrying one call (rate limits, stalled connections)

# --- Limits on one message: they are set in code because they limit the model ---
MAX_STEPS = 14               # model calls
MAX_TOKENS = 250_000         # input + output tokens


def get_api_key() -> str:
    """Read GEMINI_API_KEY from .env (or the environment) and fail clearly if it is missing."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set. Copy .env.example to .env and paste your key after the '='.")
    return key
