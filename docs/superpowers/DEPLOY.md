# Агент-разведчик — Раннбук релиза

## Сборка и запуск (Docker)

1. Заполнить `.env` по образцу `.env.example` боевыми ключами:
   `OPENROUTER_API_KEY`, `PERPLEXITY_API_KEY`, `FIRECRAWL_API_KEY`,
   `TELEGRAM_BOT_TOKEN`, `APIFY_TOKEN`. Опционально `OPENROUTER_BASE_URL`, `DB_PATH`.
2. Собрать образ: `docker compose build` (ставит ffmpeg, тянет зависимости,
   предзагружает модель faster-whisper — первая сборка дольше).
3. Запустить: `docker compose up -d`.
4. Логи: `docker compose logs -f` — проверить отсутствие preflight-предупреждений
   о ffmpeg/APIFY и успешный старт long-polling.

## Чек-лист живой верификации (выполняется вручную)

- [ ] Все боевые ключи заданы в `.env`; контейнер стартовал без ошибок загрузки.
- [ ] Бот отвечает на `/start`.
- [ ] L1 (факт, напр. «столица Франции») → ответ с источниками.
- [ ] L2 (видео, напр. «что в тренде на тикток») → анализ видео с хуками.
- [ ] L3 (видео+идеи, напр. «разбери тренды в тиктоке и придумай идеи для роликов»)
      → многосоставный отчёт (аналитика + 5 идей + проверка фактов).
- [ ] **Сверить фактические Apify-схемы** на живом `APIFY_TOKEN`: прогнать
      акторы `streamers/youtube-scraper` и `clockworks/tiktok-scraper`, сверить
      ключи ответа с нормализацией в `tools/video/adapters/youtube.py` и
      `tools/video/adapters/tiktok.py`; поправить имена полей при расхождении.
- [ ] Vision-модель (`model_vision` в `config/config.yaml`) принимает image_url
      data-URL сквозь OpenRouter (проверяется L2/L3 с визуальным анализом кадров).
- [ ] SQLite персистится: после `docker compose restart` история/кэш сохранены
      (файл в `./data/`).
- [ ] Стоимость/лимиты вызовов под контролем (rate_limit_per_min, max_concurrency,
      max_tools_per_request, idea_count).

## Триггеры отката

- Бот не отвечает на `/start` или массовые ошибки внешних API в логах.
- Превышение бюджета вызовов.

Откат: `docker compose down`, вернуть предыдущий образ/тег, `docker compose up -d`.

## Известные deploy-ограничения

- Apify sync-вызова ограничен ~300с; включён async-режим с polling
  (`apify_use_async: true`, `apify_poll_interval`) — для длинных прогонов.
- SSRF: `download_media` блокирует литеральные приватные IP и localhost;
  DNS-rebind не покрыт (источники приходят из Apify, доверенная граница).
- Размер скачиваемого медиа ограничен `max_media_bytes` (50 МБ по умолчанию).
- Dockerfile предзагружает модель Whisper `base`. При смене `whisper_model` (напр. на `small`) обновите строку preload в `Dockerfile`, иначе при первом запросе модель будет скачиваться в рантайме (медленный холодный старт).
