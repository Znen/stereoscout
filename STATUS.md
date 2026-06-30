# Агент-разведчик — Статус проекта

> Обновлено: 2026-06-30. Ветка: `main`. Тесты: **128 passed** (`-W error::DeprecationWarning`, чисто).

Telegram-бот разведки тем: запрос → оценка сложности → сбор данных (поиск/веб/видео) →
синтез отчёта с источниками → доставка. Stateless, async (aiogram), LLM через OpenRouter.

## Готовность

| Этап | Статус |
|------|--------|
| MVP — связка 1 (Perplexity) + связка 2 (Firecrawl) | ✅ готово |
| Связка 3 — видеоаналитика (Apify + локальный Whisper + vision) | ✅ готово |
| Связка 4 — разведцепь L3 (видео→смыслы→идеи→фактчек→5 идей) | ✅ готово |
| Deploy-готовность (хардинг + Docker + раннбук) | ✅ готово |
| Боевой запуск (живые ключи) | ⏳ см. `docs/superpowers/DEPLOY.md` |

## Что умеет

- **L1** — фактический вопрос → Perplexity, ответ с источниками.
- **L2** — сложный/видео-запрос → + Firecrawl и/или `analyze_videos` (YouTube нативные
  субтитры, TikTok локальный Whisper; кадры → vision-модель; хуки/смыслы).
- **L3** — глобальный творческий запрос (видео + идеи) → детерминированная разведцепь:
  видео → смыслы → идеи-гипотезы → фактчек (Perplexity) → 5 финальных идей → отчёт.
- Голосовой ввод (faster-whisper), rate-limit + семафор конкуренции, SQLite история/кэш,
  доставка резюме + `.md` вложением, деградация на каждом шаге.

## Архитектура (ключевые модули)

- `bot/` — handlers (текст/голос), pipeline (роутинг L1/L2/L3), middleware, preflight, main.
- `orchestrator/` — classifier (L1/L2/L3), loop (свободный tool-calling), recon (цепь L3).
- `tools/` — perplexity, firecrawl, registry; `tools/video/` — apify_client (sync + async-polling),
  adapters (youtube/tiktok + реестр), media (cap+SSRF), transcribe (faster-whisper),
  frames (ffmpeg), vision, processor, tool (`analyze_videos`).
- `assembler/`, `llm/` (OpenRouter, роли по этапам), `storage/` (SQLite + JSON-кэш), `config/`.
- Docker: `Dockerfile`, `docker-compose.yml`, `.dockerignore`.

## Документы

- Спеки/планы: `docs/superpowers/specs/`, `docs/superpowers/plans/`.
- Раннбук релиза + чек-лист живой верификации: `docs/superpowers/DEPLOY.md`.
- Прогресс исполнения: `.superpowers/sdd/progress.md` (локальный, не в git).

## До боевого запуска (требует живых ключей — детали в DEPLOY.md)

Все код-блокеры закрыты. Открыто только то, что нельзя проверить без боевых ключей/Docker:
1. Заполнить `.env` боевыми ключами (вкл. `APIFY_TOKEN`).
2. `docker compose build && docker compose up -d`.
3. Сверить фактические Apify-схемы YouTube/TikTok на живом токене → поправить адаптеры при расхождении.
4. Подтвердить реальный `model_vision` id сквозь OpenRouter.
5. Прогнать `/start` и L1/L2/L3.

## Опционально позже

Webhook вместо long-polling, миграция на Supabase/Postgres, CI/CD, метрики/healthcheck,
non-root Docker, follow-up Minor (дедуп URL, тест TikTok-пути, Apify poll-edge).
