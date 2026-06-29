# 04 — Инструменты и интеграции

Каждый инструмент — изолированный модуль в `tools/` с единым интерфейсом: **вход (params) → выход (data + sources)**. Вызывается оркестратором через function-calling.

> Примечание: MCP-серверы (Firecrawl, GitHub, Supabase, Context7) — это **инструменты разработки** (доступ из IDE/Claude при кодинге), а не рантайм бота. В проде бот вызывает сервисы по их HTTP API.

## OpenRouter (ядро LLM) — MVP
- Роль: оркестрация (tool-calling), синтез ответа; на этапе 2 — анализ смыслов/генерация идей.
- Единый OpenAI-совместимый шлюз к моделям (GPT / Claude / Gemini / …): модель меняется через `.env` без правки кода.
- Модель: формат `provider/model` (напр. `openai/gpt-4o`); должна поддерживать tool-calling.
- Доступ: `OPENROUTER_API_KEY` + `OPENROUTER_BASE_URL`.

## Связка 1 — Perplexity — MVP
- Роль: поиск свежих данных + подтверждающие ссылки (фактчек).
- Интерфейс: `perplexity_search(query) → {answer, citations[]}`.

## Связка 2 — Firecrawl — MVP
- Роль: парсинг сайтов, статей, PDF в структурированный текст.
- Интерфейс: `firecrawl_scrape(url|query) → {content, source}` (свой модуль `tools/firecrawl.py`, HTTP API).
- Активация: при усложнении (L2+).

## Связка 3 — Apify — _этап 2_
- Роль: парсинг релевантных видео из соцсетей.
- Интерфейс: `apify_videos(query, filters) → [{url, platform, views, ...}]`.
- Фильтр: целевые видео (напр. > 1 млн просмотров).

## Связка 4 — Whisper — _этап 2_
- Роль: транскрибация аудио видео в текст.
- Провайдер: отдельный ASR (OpenRouter аудио не поддерживает) — OpenAI Whisper API / Groq / локальный Whisper.
- Интерфейс: `whisper_transcribe(audio|url) → {transcript}`.

## Хранилище — SQLite (MVP)
- Таблицы: `requests` (история), `cache` (кэш ответов по хэшу запроса).
- Миграция на Supabase/Postgres — на этапе 2 (база видео).

## Сводка статусов

| Инструмент | Статус |
|-----------|--------|
| OpenRouter (LLM-шлюз) | MVP |
| Perplexity | MVP |
| Firecrawl | MVP |
| SQLite | MVP |
| Apify | этап 2 |
| Whisper | этап 2 |
| Supabase | этап 2 (опц.) |

## Требуемые ключи/доступы (todo)

- `OPENROUTER_API_KEY` (+ `OPENROUTER_BASE_URL`)
- `PERPLEXITY_API_KEY`
- `FIRECRAWL_API_KEY`
- `TELEGRAM_BOT_TOKEN`
- _этап 2:_ `APIFY_TOKEN`, `OPENAI_API_KEY` (Whisper/ASR), `SUPABASE_*`
