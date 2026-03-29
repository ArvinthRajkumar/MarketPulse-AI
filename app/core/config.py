import logging
import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("marketpulse")

APP_TITLE = "MarketPulse AI"
INDIA_TZ = ZoneInfo("Asia/Kolkata")
GROQ_MODEL = "llama-3.3-70b-versatile"
MAX_INPUT_LENGTH = 500

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
TEST_API_KEY = os.getenv("TEST_API_KEY", "")

_groq_api_key = os.getenv("GROQ_API_KEY")
groq_client = Groq(api_key=_groq_api_key) if _groq_api_key else None
