"""Global settings for the Marico voice-agent prototype (design v6, sections 4, 5, 12)."""
from datetime import date
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent
XLSX = ROOT / "Marico_Synthetic_Data.xlsx"
DB_PATH = ROOT / "data" / "marico.db"
RUNS_DIR = Path(os.getenv("MARICO_RUNS_DIR", ROOT / "runs"))

SIM_DATE = date(2026, 11, 20)          # every Days_Since_Last_Order is counted from this date (5.1)
TZ = "+05:30"

PITCH_LIMIT = 3                        # suggestions pitched per call (7.1)
BUFFER_DAYS = 7                        # need = until next call + 1 week
CROSS_SELL_TRIAL = 6                   # units for a new-SKU cross-sell trial (7.4)
ITEM_OFFER_TURNS = 2                   # an item offer is valid for the next 2 retailer turns (9.2)

DEMO_LANGUAGES = {"Hindi", "English", "Tamil"}

# Language plan (5.3): STT code, TTS code, TTS model, reply/template language.
LANGUAGES = {
    "Hindi":     {"stt": "hi-IN", "tts": "hi-IN", "tts_model": "bulbul:v4-flash", "say": "hi"},
    "English":   {"stt": "en-IN", "tts": "en-IN", "tts_model": "bulbul:v4-flash", "say": "en"},
    "Tamil":     {"stt": "ta-IN", "tts": "ta-IN", "tts_model": "bulbul:v4-flash", "say": "ta"},
    "Gujarati":  {"stt": "gu-IN", "tts": "gu-IN", "tts_model": "bulbul:v4-flash", "say": "en"},
    "Marathi":   {"stt": "mr-IN", "tts": "mr-IN", "tts_model": "bulbul:v4-flash", "say": "en"},
    "Telugu":    {"stt": "te-IN", "tts": "te-IN", "tts_model": "bulbul:v4-flash", "say": "en"},
    "Kannada":   {"stt": "kn-IN", "tts": "kn-IN", "tts_model": "bulbul:v4-flash", "say": "en"},
    "Bengali":   {"stt": "bn-IN", "tts": "bn-IN", "tts_model": "bulbul:v4-flash", "say": "en"},
    "Malayalam": {"stt": "ml-IN", "tts": "ml-IN", "tts_model": "bulbul:v3", "say": "en"},
    "Odia":      {"stt": "or-IN", "tts": "od-IN", "tts_model": "bulbul:v3", "say": "en"},
    "Assamese":  {"stt": "as-IN", "tts": None, "tts_model": None, "say": "hi"},   # fallback to Hindi
}

SEGMENT_WEIGHT = {"High": 1.3, "Medium": 1.1, "Rural / Semi-urban": 1.0, "Rural/Semi-urban": 1.0, "Low": 0.9}

# LLM options (4, 4.1). Both are called through their OpenAI-compatible endpoints.
LLM_OPTIONS = {
    "gemini": {
        "model": os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": "GEMINI_API_KEY",
        "extra": {"reasoning_effort": "low"},
    },
    "sarvam": {
        "model": os.getenv("SARVAM_LLM_MODEL", "sarvam-105b"),
        "base_url": "https://api.sarvam.ai/v1",
        "key_env": "SARVAM_API_KEY",
        "extra": {"reasoning_effort": None},
    },
}
LLM_FIRST_TOKEN_TIMEOUT_S = 2.0
