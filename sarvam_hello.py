"""One Sarvam chat completion call. Run: .venv/bin/python sarvam_hello.py"""
import os

from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv()
key = os.environ.get("SARVAM_API_KEY")
if not key:
    raise SystemExit("SARVAM_API_KEY is empty: paste your key into .env first.")

client = SarvamAI(api_subscription_key=key)
response = client.chat.completions(
    model="sarvam-105b-conversations",
    messages=[{"role": "user", "content": "Say hello in Hindi and English, in one short line."}],
)
print(response.choices[0].message.content)
