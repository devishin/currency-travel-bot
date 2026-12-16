# currency-travel-bot

Telegram-бот для бюджета в путешествии: **pyTelegramBotAPI**, **exchangerate.host**, **SQLite**.

## Возможности

- кошельки по странам, несколько путешествий, переключение
- курс через `current_api.py` (`/live`, `/convert`)
- подтверждение курса или свой курс (обменник)
- расходы в валюте страны пребывания, остаток в двух валютах
- inline-меню и команды `/start`, `/newtrip`, `/switch`, `/balance`, `/history`, `/setrate`

## Файлы

| Файл | Описание |
|------|----------|
| `current_api.py` | API exchangerate.host |
| `bot.py` | Telegram-бот |
| `database.py` | SQLite |
| `countries.py` | страна → валюта |
| `requirements.txt` | requests, python-dotenv, pyTelegramBotAPI |

## Установка

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

В `.env`: `BOT_TOKEN`, `CURRENCY_API_KEY`.

```powershell
python current_api.py
python bot.py
```

## Сдача

Отдельный репозиторий **currency-travel-bot** на GitHub.