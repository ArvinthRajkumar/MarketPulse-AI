import logging
import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("marketpulse")
# On Lambda the runtime has already attached a root handler, so basicConfig is
# a no-op and the root level stays WARNING: every logger.info (request ids,
# "Reply sent") was silently dropped from CloudWatch. Set the level explicitly.
logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

APP_TITLE = "MarketPulse AI"
INDIA_TZ = ZoneInfo("Asia/Kolkata")
# Ordered model fallback chain (see app/services/llm.py). GROQ_MODELS is a
# comma-separated list; the older single GROQ_MODEL is still accepted. Groq
# retired llama-3.3-70b-versatile (404 model_not_found) and production went
# silent, so a single hardcoded model is no longer enough. gpt-oss-120b is a
# reasoning model and gets its own token/effort settings in llm.py.
DEFAULT_GROQ_MODELS = "qwen/qwen3.8-27b,openai/gpt-oss-120b"
GROQ_MODELS = [
    m.strip()
    for m in (os.getenv("GROQ_MODELS") or os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODELS).split(",")
    if m.strip()
]
GROQ_MODEL = GROQ_MODELS[0] if GROQ_MODELS else ""  # backward compatibility
MAX_INPUT_LENGTH = int(os.getenv("MAX_INPUT_LENGTH", "500"))
MAX_OUTPUT_LENGTH = int(os.getenv("MAX_OUTPUT_LENGTH", "1000"))
LOW_STOCK_THRESHOLD_QTY = float(os.getenv("LOW_STOCK_THRESHOLD_QTY", "5"))
LOW_STOCK_ALERT_DAYS = int(os.getenv("LOW_STOCK_ALERT_DAYS", "1"))
LOW_STOCK_ALERT_COOLDOWN_HOURS = int(os.getenv("LOW_STOCK_ALERT_COOLDOWN_HOURS", "24"))
RESTOCK_LOAN_AMOUNT = int(os.getenv("RESTOCK_LOAN_AMOUNT", "10000"))
WORKING_CAPITAL_LOAN_AMOUNT = int(os.getenv("WORKING_CAPITAL_LOAN_AMOUNT", "50000"))
# Loan prompts (low-stock loan button, post-restock working capital offer,
# waitlist reply) are a Phase 1 demo with no real lending behind them. Off
# unless explicitly enabled; when on, LOAN_WAITLIST_URL must be set (there is
# no placeholder fallback any more).
LOAN_FEATURE_ENABLED = os.getenv("LOAN_FEATURE_ENABLED", "").strip().lower() in {"1", "true", "yes"}
LOAN_WAITLIST_URL = os.getenv("LOAN_WAITLIST_URL", "").strip()

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
TEST_API_KEY = os.getenv("TEST_API_KEY", "")
# /test runs the full pipeline and writes to the given store's data, so it is
# off unless explicitly enabled, and then only for these numbers (digits only,
# comma separated). An empty allowlist rejects every number.
ENABLE_TEST_ENDPOINT = os.getenv("ENABLE_TEST_ENDPOINT", "").strip().lower() in {"1", "true", "yes"}
TEST_ALLOWED_NUMBERS = frozenset(
    n.strip().lstrip("+") for n in os.getenv("TEST_ALLOWED_NUMBERS", "").split(",") if n.strip()
)
ALERTS_API_KEY = os.getenv("ALERTS_API_KEY", "")
WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v22.0")
SARVAM_MODEL = os.getenv("SARVAM_MODEL", "saarika:v2.5")
MAX_AUDIO_BYTES = int(os.getenv("MAX_AUDIO_BYTES", str(10 * 1024 * 1024)))
STALE_MESSAGE_MAX_AGE_SECONDS = int(os.getenv("STALE_MESSAGE_MAX_AGE_SECONDS", "600"))
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "20"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
REORDER_DAYS_THRESHOLD = int(os.getenv("REORDER_DAYS_THRESHOLD", "7"))
REORDER_RESTOCK_DAYS = int(os.getenv("REORDER_RESTOCK_DAYS", "30"))
PENDING_STATE_TTL_HOURS = int(os.getenv("PENDING_STATE_TTL_HOURS", "24"))

_groq_api_key = os.getenv("GROQ_API_KEY")
# Per-attempt timeout. Retries are done by app/services/llm.py (not the SDK)
# so that every attempt across every model in one message shares
# LLM_BUDGET_SECONDS, which keeps a text message inside API Gateway's 29 s.
GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS", "6"))
LLM_BUDGET_SECONDS = float(os.getenv("LLM_BUDGET_SECONDS", "18"))
groq_client = Groq(api_key=_groq_api_key, timeout=GROQ_TIMEOUT_SECONDS, max_retries=0) if _groq_api_key else None


def validate_runtime_config() -> None:
    """Raise RuntimeError if any critical environment variable is missing.

    Called from init_db() so the Lambda cold-start fails immediately rather
    than crashing silently on the first real request.
    """
    _REQUIRED = [
        "DATABASE_URL",
        "GROQ_API_KEY",
        "WHATSAPP_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_APP_SECRET",
        "VERIFY_TOKEN",
    ]
    missing = [v for v in _REQUIRED if not os.getenv(v)]
    if LOAN_FEATURE_ENABLED and not LOAN_WAITLIST_URL:
        missing.append("LOAN_WAITLIST_URL (required when LOAN_FEATURE_ENABLED)")
    if missing:
        raise RuntimeError(
            "Missing required environment variables: "
            + ", ".join(missing)
            + ". Application cannot start."
        )
