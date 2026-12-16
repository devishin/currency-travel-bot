"""Страна → валюта (ISO 4217)."""

from __future__ import annotations

_COUNTRY_MAP: dict[str, tuple[str, str]] = {
    "россия": ("Россия", "RUB"),
    "russia": ("Россия", "RUB"),
    "рф": ("Россия", "RUB"),
    "италия": ("Италия", "EUR"),
    "italy": ("Италия", "EUR"),
    "германия": ("Германия", "EUR"),
    "китай": ("Китай", "CNY"),
    "china": ("Китай", "CNY"),
    "турция": ("Турция", "TRY"),
    "сша": ("США", "USD"),
    "usa": ("США", "USD"),
    "япония": ("Япония", "JPY"),
    "великобритания": ("Великобритания", "GBP"),
    "зимбабве": ("Зимбабве", "ZWL"),
    "zimbabwe": ("Зимбабве", "ZWL"),
}


class CountryError(Exception):
    pass


def resolve_country(text: str) -> tuple[str, str]:
    key = text.strip().lower().replace("ё", "е")
    if not key:
        raise CountryError("Введите страну")
    if key in _COUNTRY_MAP:
        return _COUNTRY_MAP[key]
    for pair in _COUNTRY_MAP.values():
        if key == pair[0].lower():
            return pair
    raise CountryError(f"Страна «{text}» не найдена. Примеры: Россия, Италия, Китай")