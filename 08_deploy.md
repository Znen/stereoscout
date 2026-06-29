# 08 — Развёртывание (Deploy) — план

> Детализируется на этапе 5. Здесь — каркас.

## Среда

- Python 3.x, зависимости в `requirements.txt` / `pyproject.toml`.
- Секреты в `.env` (не в git): `OPENAI / PERPLEXITY / FIRECRAWL / TELEGRAM`, позже `APIFY / SUPABASE`.

## Запуск

- Локально: long-polling `aiogram`.
- Прод: VPS/контейнер (Docker), процесс-менеджер (systemd/pm2) или webhook.

## Чек-лист релиза

- Ключи заданы, бот отвечает на `/start`.
- SQLite инициализируется, история пишется.
- Логи и обработка ошибок включены.
- Лимиты вызовов (стоимость) настроены.

## Этап 2

- Подключение Apify/Whisper, миграция на Supabase, масштабирование.
