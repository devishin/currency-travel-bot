"""
Telegram-бот «Финансовый помощник» (pyTelegramBotAPI + SQLite + current_api).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import telebot
from telebot import apihelper, types

from config import BOT_TOKEN, DB_PATH, TELEGRAM_PROXY, check_config
from countries import CountryError, resolve_country
from current_api import CurrencyApiError, convert_currency, from_per_to_rate
from database import (
    add_expense,
    clear_rate_override,
    connect,
    create_trip,
    effective_from_per_to,
    get_active_trip,
    get_trip,
    init_db,
    list_expenses,
    list_trips,
    set_active_trip,
    set_rate,
    spent_to,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
db = connect(DB_PATH)


def _safe_answer(call: types.CallbackQuery, text: str | None = None) -> None:
    try:
        bot.answer_callback_query(call.id, text=text)
    except Exception as exc:
        logger.warning("answer_callback_query: %s", exc)


def _handle_callback_error(call: types.CallbackQuery, exc: Exception) -> None:
    logger.exception("callback %s: %s", getattr(call, "data", None), exc)
    _safe_answer(call, "Ошибка, см. лог бота")
    try:
        bot.send_message(
            call.message.chat.id,
            f"⚠️ Не удалось обработать нажатие. Попробуйте /start или /newtrip.\n<i>{exc}</i>",
        )
    except Exception:
        pass


@dataclass
class Wizard:
    step: str = ""
    from_country: str = ""
    from_currency: str = ""
    to_country: str = ""
    to_currency: str = ""
    from_per_to: float = 0.0


@dataclass
class PendingExpense:
    trip_id: int
    amount_to: float
    amount_from: float


wizards: dict[int, Wizard] = {}
pending: dict[int, PendingExpense] = {}


def _fmt(n: float) -> str:
    return f"{n:,.2f}".replace(",", " ")


def welcome_text() -> str:
    return (
        "👋 <b>Финансовый помощник</b>\n\n"
        "• управление финансами в путешествиях\n"
        "• кошельки для разных стран\n"
        "• конвертация по курсу <b>exchangerate.host</b>\n"
        "• расходы и остаток в двух валютах\n\n"
        "Выберите действие в меню ниже или команды: "
        "/newtrip, /switch, /balance, /history, /setrate"
    )


def main_menu() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("✈ Создать новое путешествие", callback_data="menu:new"),
        types.InlineKeyboardButton("🗂 Мои путешествия", callback_data="menu:trips"),
        types.InlineKeyboardButton("💰 Баланс", callback_data="menu:balance"),
        types.InlineKeyboardButton("📒 История расходов", callback_data="menu:history"),
        types.InlineKeyboardButton("📈 Изменить курс", callback_data="menu:rate"),
    )
    return kb


def balance_text(trip) -> str:
    spent = spent_to(db, int(trip["id"]))
    left_to = float(trip["initial_to"]) - spent
    fpt = effective_from_per_to(trip)
    left_from = left_to * fpt
    tag = " (тестовый курс)" if trip["rate_override"] else ""
    return (
        f"<b>{trip['title']}</b>\n"
        f"Курс: {_fmt(fpt)} {trip['from_currency']} за 1 {trip['to_currency']}{tag}\n\n"
        f"Остаток: <b>{_fmt(left_to)} {trip['to_currency']}</b> "
        f"= <b>{_fmt(left_from)} {trip['from_currency']}</b>\n"
        f"Потрачено: {_fmt(spent)} {trip['to_currency']}"
    )


def history_text(trip) -> str:
    rows = list_expenses(db, int(trip["id"]))
    if not rows:
        return f"По путешествию «{trip['title']}» расходов пока нет."
    lines = [f"<b>История — {trip['title']}</b>"]
    for r in rows:
        lines.append(
            f"• {r['created_at']}: −{_fmt(r['amount_to'])} {trip['to_currency']} "
            f"(≈ {_fmt(r['amount_from'])} {trip['from_currency']})"
        )
    return "\n".join(lines)


def start_new_trip(chat_id: int, user_id: int) -> None:
    wizards[user_id] = Wizard(step="from")
    bot.send_message(chat_id, "Страна выезда (например Россия):")


@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message) -> None:
    bot.send_message(message.chat.id, welcome_text(), reply_markup=main_menu())


@bot.message_handler(commands=["newtrip"])
def cmd_newtrip(message: types.Message) -> None:
    start_new_trip(message.chat.id, message.from_user.id)


@bot.message_handler(commands=["balance"])
def cmd_balance(message: types.Message) -> None:
    trip = get_active_trip(db, message.from_user.id)
    if not trip:
        bot.send_message(message.chat.id, "Нет путешествий. /newtrip или меню.")
        return
    bot.send_message(message.chat.id, balance_text(trip), reply_markup=main_menu())


@bot.message_handler(commands=["history"])
def cmd_history(message: types.Message) -> None:
    trip = get_active_trip(db, message.from_user.id)
    if not trip:
        bot.send_message(message.chat.id, "Нет путешествий.")
        return
    bot.send_message(message.chat.id, history_text(trip), reply_markup=main_menu())


@bot.message_handler(commands=["switch"])
def cmd_switch(message: types.Message) -> None:
    show_trip_list(message.chat.id, message.from_user.id)


@bot.message_handler(commands=["setrate"])
def cmd_setrate(message: types.Message) -> None:
    trip = get_active_trip(db, message.from_user.id)
    if not trip:
        bot.send_message(message.chat.id, "Сначала создайте путешествие.")
        return
    wizards[message.from_user.id] = Wizard(step="setrate")
    bot.send_message(
        message.chat.id,
        f"Введите курс: сколько {trip['from_currency']} за 1 {trip['to_currency']} "
        f"(сейчас {_fmt(effective_from_per_to(trip))}):",
    )


def show_trip_list(chat_id: int, user_id: int) -> None:
    trips = list_trips(db, user_id)
    if not trips:
        bot.send_message(chat_id, "Путешествий нет. Создайте новое.")
        return
    kb = types.InlineKeyboardMarkup()
    for t in trips:
        kb.add(
            types.InlineKeyboardButton(
                f"#{t['id']} {t['title']}",
                callback_data=f"trip:{t['id']}",
            )
        )
    bot.send_message(chat_id, "Выберите активное путешествие:", reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("menu:"))
def on_menu(call: types.CallbackQuery) -> None:
    _safe_answer(call)
    if not call.message:
        return
    try:
        uid = call.from_user.id
        chat = call.message.chat.id
        action = call.data.split(":", 1)[1]
        logger.info("menu:%s user=%s", action, uid)
        if action == "new":
            start_new_trip(chat, uid)
        elif action == "trips":
            show_trip_list(chat, uid)
        elif action == "balance":
            trip = get_active_trip(db, uid)
            text = balance_text(trip) if trip else "Нет путешествий."
            bot.send_message(chat, text, reply_markup=main_menu())
        elif action == "history":
            trip = get_active_trip(db, uid)
            text = history_text(trip) if trip else "Нет путешествий."
            bot.send_message(chat, text, reply_markup=main_menu())
        elif action == "rate":
            trip = get_active_trip(db, uid)
            if not trip:
                bot.send_message(chat, "Сначала создайте путешествие.")
                return
            wizards[uid] = Wizard(step="setrate")
            bot.send_message(
                chat,
                f"Курс ({trip['from_currency']} за 1 {trip['to_currency']}):",
            )
        else:
            bot.send_message(chat, "Неизвестный пункт меню. /start")
    except Exception as exc:
        _handle_callback_error(call, exc)


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("trip:"))
def on_trip_pick(call: types.CallbackQuery) -> None:
    trip_id = int(call.data.split(":")[1])
    set_active_trip(db, call.from_user.id, trip_id)
    trip = get_trip(db, trip_id)
    bot.answer_callback_query(call.id, "Активный кошелёк выбран")
    if trip:
        bot.send_message(call.message.chat.id, balance_text(trip), reply_markup=main_menu())


@bot.callback_query_handler(func=lambda c: c.data in ("rate:yes", "rate:no"))
def on_rate_confirm(call: types.CallbackQuery) -> None:
    uid = call.from_user.id
    w = wizards.get(uid)
    if not w or w.step != "confirm_rate":
        bot.answer_callback_query(call.id)
        return
    bot.answer_callback_query(call.id)
    if call.data == "rate:no":
        w.step = "manual_rate"
        bot.send_message(
            call.message.chat.id,
            f"Введите свой курс: {w.from_currency} за 1 {w.to_currency}",
        )
        return
    w.step = "budget"
    bot.send_message(
        call.message.chat.id,
        f"Начальная сумма в {w.from_currency} (например 200000):",
    )


@bot.callback_query_handler(func=lambda c: c.data in ("exp:yes", "exp:no"))
def on_expense_confirm(call: types.CallbackQuery) -> None:
    uid = call.from_user.id
    bot.answer_callback_query(call.id)
    pend = pending.pop(uid, None)
    if not pend:
        return
    if call.data == "exp:no":
        bot.send_message(call.message.chat.id, "Расход не записан.")
        return
    trip = get_trip(db, pend.trip_id)
    if not trip:
        return
    add_expense(db, trip, pend.amount_to)
    trip = get_trip(db, pend.trip_id)
    bot.send_message(
        call.message.chat.id,
        "Расход учтён.\n" + balance_text(trip),
        reply_markup=main_menu(),
    )


@bot.message_handler(func=lambda m: True, content_types=["text"])
def on_text(message: types.Message) -> None:
    if not message.from_user or not message.text:
        return
    uid = message.from_user.id
    text = message.text.strip()

    if text.startswith("/"):
        return

    w = wizards.get(uid)
    if w and w.step:
        handle_wizard(message, w, text)
        return

    if re.fullmatch(r"[\d\s.,]+", text):
        handle_amount_message(message, text)
        return

    bot.send_message(
        message.chat.id,
        "Не понял сообщение. Используйте меню или /start.",
        reply_markup=main_menu(),
    )


def handle_wizard(message: types.Message, w: Wizard, text: str) -> None:
    uid = message.from_user.id
    chat = message.chat.id
    try:
        if w.step == "from":
            country, ccy = resolve_country(text)
            w.from_country, w.from_currency = country, ccy
            w.step = "to"
            bot.send_message(chat, f"{country}, валюта {ccy}.\nСтрана назначения:")
            return
        if w.step == "to":
            country, ccy = resolve_country(text)
            if ccy == w.from_currency and country != w.from_country:
                bot.send_message(chat, "Выберите страну с другой валютой назначения.")
                return
            w.to_country, w.to_currency = country, ccy
            _, fpt = from_per_to_rate(w.from_currency, w.to_currency)
            w.from_per_to = fpt
            w.step = "confirm_rate"
            kb = types.InlineKeyboardMarkup()
            kb.row(
                types.InlineKeyboardButton("✅ Подходит", callback_data="rate:yes"),
                types.InlineKeyboardButton("❌ Свой курс", callback_data="rate:no"),
            )
            bot.send_message(
                chat,
                f"{w.from_country} → {w.to_country}\n"
                f"Курс API: <b>{_fmt(fpt)} {w.from_currency}</b> за 1 {w.to_currency}.\n"
                "Подходит?",
                reply_markup=kb,
            )
            return
        if w.step == "manual_rate":
            w.from_per_to = _parse_amount(text)
            w.step = "budget"
            bot.send_message(chat, f"Сумма в {w.from_currency} для поездки:")
            return
        if w.step == "budget":
            amount_from = _parse_amount(text)
            conv = convert_currency(amount_from, w.from_currency, w.to_currency)
            amount_to = float(conv.get("result", 0))
            if amount_to <= 0:
                raise CurrencyApiError("Не удалось конвертировать бюджет")
            title = f"{w.from_country} → {w.to_country}"
            tid = create_trip(
                db,
                uid,
                title=title,
                from_country=w.from_country,
                to_country=w.to_country,
                from_currency=w.from_currency,
                to_currency=w.to_currency,
                from_per_to=w.from_per_to,
                initial_from=amount_from,
                initial_to=amount_to,
            )
            wizards.pop(uid, None)
            trip = get_trip(db, tid)
            bot.send_message(
                chat,
                f"Путешествие #{tid} создано.\n"
                f"{_fmt(amount_from)} {w.from_currency} ≈ {_fmt(amount_to)} {w.to_currency}\n\n"
                + balance_text(trip),
                reply_markup=main_menu(),
            )
            return
        if w.step == "setrate":
            trip = get_active_trip(db, uid)
            if not trip:
                wizards.pop(uid, None)
                return
            set_rate(db, int(trip["id"]), _parse_amount(text))
            wizards.pop(uid, None)
            trip = get_trip(db, int(trip["id"]))
            bot.send_message(chat, "Курс обновлён.\n" + balance_text(trip), reply_markup=main_menu())
    except (CountryError, ValueError, CurrencyApiError) as exc:
        bot.send_message(chat, f"⚠️ {exc}")


def handle_amount_message(message: types.Message, text: str) -> None:
    uid = message.from_user.id
    trip = get_active_trip(db, uid)
    if not trip or wizards.get(uid):
        return
    try:
        amount_to = _parse_amount(text)
        conv = convert_currency(amount_to, trip["to_currency"], trip["from_currency"])
        amount_from = float(conv.get("result", 0))
        fpt = effective_from_per_to(trip)
        amount_from_alt = amount_to * fpt
        amount_from = amount_from if amount_from > 0 else amount_from_alt
        pending[uid] = PendingExpense(int(trip["id"]), amount_to, amount_from)
        kb = types.InlineKeyboardMarkup()
        kb.row(
            types.InlineKeyboardButton("✅ Да", callback_data="exp:yes"),
            types.InlineKeyboardButton("❌ Нет", callback_data="exp:no"),
        )
        bot.send_message(
            message.chat.id,
            f"<b>{_fmt(amount_to)} {trip['to_currency']}</b> = "
            f"<b>{_fmt(amount_from)} {trip['from_currency']}</b>\n"
            "Учесть как расход?",
            reply_markup=kb,
        )
    except (ValueError, CurrencyApiError) as exc:
        bot.send_message(message.chat.id, f"⚠️ {exc}")


def _parse_amount(text: str) -> float:
    val = float(text.replace(" ", "").replace(",", "."))
    if val <= 0:
        raise ValueError("Введите положительное число")
    return val


def main() -> None:
    check_config()
    init_db(db)
    if TELEGRAM_PROXY:
        apihelper.proxy = {"http": TELEGRAM_PROXY, "https": TELEGRAM_PROXY}
        logging.info("Telegram proxy: %s", TELEGRAM_PROXY)
    bot.remove_webhook()
    logging.info("Бот запущен, БД %s", DB_PATH)
    bot.infinity_polling(
        skip_pending=True,
        allowed_updates=["message", "callback_query"],
        logger_level=logging.INFO,
    )


if __name__ == "__main__":
    main()