"""Модуль работы с api.exchangerate.host."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

LIVE_URL = "https://api.exchangerate.host/live"
CONVERT_URL = "https://api.exchangerate.host/convert"


class CurrencyApiError(Exception):
    """Ошибка запроса к exchangerate.host."""


def _api_key() -> str:
    key = (os.getenv("CURRENCY_API_KEY") or "").strip()
    if not key:
        raise CurrencyApiError("Задайте CURRENCY_API_KEY в .env")
    return key


def _check_response(data: dict) -> dict:
    if not data.get("success"):
        err = data.get("error") or {}
        msg = err.get("info", err.get("type", "ошибка API")) if isinstance(err, dict) else str(err)
        raise CurrencyApiError(str(msg))
    return data


def get_current_rate(
    default: str = "USD",
    currencies: list[str] | None = None,
) -> dict[str, Any]:
    if currencies is None:
        currencies = ["EUR", "GBP", "JPY"]
    params = {
        "access_key": _api_key(),
        "source": default.strip().upper(),
        "currencies": ",".join(c.strip().upper() for c in currencies),
    }
    response = requests.get(LIVE_URL, params=params, timeout=30)
    response.raise_for_status()
    return _check_response(response.json())


def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict[str, Any]:
    params = {
        "access_key": _api_key(),
        "from": from_currency.strip().upper(),
        "to": to_currency.strip().upper(),
        "amount": amount,
    }
    response = requests.get(CONVERT_URL, params=params, timeout=30)
    response.raise_for_status()
    return _check_response(response.json())


def from_per_to_rate(home: str, abroad: str) -> tuple[float, float]:
    """(to_per_from, from_per_to) — home за 1 единицу abroad через /live или /convert."""
    data = get_current_rate(home, [abroad])
    pair = f"{home.upper()}{abroad.upper()}"
    quotes = data.get("quotes") or {}
    if pair in quotes and float(quotes[pair]) > 0:
        to_per_from = float(quotes[pair])
        return to_per_from, 1.0 / to_per_from
    conv = convert_currency(1, home, abroad)
    info = conv.get("info") or {}
    rate = info.get("rate")
    to_per_from = float(rate if rate is not None else conv.get("result", 0))
    if to_per_from <= 0:
        raise CurrencyApiError(f"Курс {home}→{abroad} недоступен")
    return to_per_from, 1.0 / to_per_from


if __name__ == "__main__":
    data = get_current_rate(default="RUB", currencies=["USD", "EUR", "GBP", "JPY", "CNY"])
    print(data.get("quotes"))
    print(convert_currency(100, "USD", "EUR"))