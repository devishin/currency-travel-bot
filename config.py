import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DB_PATH = os.getenv("WALLET_DB_PATH", str(BASE_DIR / "wallet.db"))


def check_config() -> None:
    if not BOT_TOKEN:
        raise SystemExit("Задайте BOT_TOKEN в .env")
    if not (os.getenv("CURRENCY_API_KEY") or "").strip():
        raise SystemExit("Задайте CURRENCY_API_KEY в .env")