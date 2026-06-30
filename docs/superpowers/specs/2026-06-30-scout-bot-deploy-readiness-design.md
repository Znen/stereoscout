# Агент-разведчик — Подготовка к боевому запуску (Deploy-готовность) — Design Spec

> Дата: 2026-06-30. Статус: одобрено к написанию плана.
> Предшествует: MVP (связки 1–2) + связка 3 (видео) + связка 4 (разведцепь). Все связки реализованы; 104 теста проходят.

## Цель

Закрыть deploy-блокеры связок 3/4 и привести проект к боевой готовности: код-хардинг (лимит/SSRF скачивания, Apify async-run+polling), preflight-проверки, прод-критичные фиксы (утечка RateLimiter, None-guard), Docker-артефакты (ffmpeg + предзагрузка модели), раннбук релиза с чек-листом живой верификации.

## Решения (зафиксированы на брейншторме)

- **Деплой — Docker** (Dockerfile + docker-compose; ffmpeg в образе, модель faster-whisper предзагружается на build, секреты через env).
- **Блокеры с живыми ключами** (Apify-акторы, vision сквозь шлюз) — код по докам + разумные дефолты; финальная сверка на живом API делается пользователем по чек-листу.
- **Включаем прод-критичные Minor**: утечка `RateLimiter._events`, None-guard `event.from_user`. Косметические Minor — вне охвата.

## Глобальные ограничения (наследуются)

- Python 3.11+; весь сетевой I/O async (`httpx.AsyncClient`).
- Контракты — pydantic v2 / dataclass Settings; новые поля `Settings` — с дефолтами в конце dataclass (не ломать позиционные конструкторы в тестах).
- TDD: сначала падающий тест, затем минимальная реализация. Частые коммиты.
- Секреты только в `.env`; поведение — в `config/config.yaml`.
- Ядро бота не переписывается; изменения точечные и обратносовместимые.
- Запуск тестов: `./.venv/Scripts/python.exe -m pytest`. Тесты не ходят в сеть / не грузят модели / не вызывают ffmpeg — всё через фейки/respx/инъекцию.

## Структура файлов

```
tools/video/media.py          + лимит размера (max_media_bytes) + SSRF-guard (схема/хост)
tools/video/apify_client.py   + async-run + polling режим (для >300с)
bot/preflight.py              НОВЫЙ: check_environment(settings) -> list[str] (предупреждения)
bot/main.py                   вызов preflight перед start_polling; лог предупреждений
bot/middleware.py             RateLimiter eviction пустых очередей + None-guard from_user
config/settings.py            + max_media_bytes, apify_poll_interval, apify_use_async
config/config.yaml            + соответствующие поля + дефолт model_vision
.env.example                  без изменений по составу (все ключи уже есть)
Dockerfile                    НОВЫЙ
docker-compose.yml            НОВЫЙ
.dockerignore                 НОВЫЙ
docs/superpowers/DEPLOY.md    НОВЫЙ: раннбук + чек-лист живой верификации
tests/...                     по каждому код-изменению
```

## Раздел 1 — Код-блокеры

### 1a. `download_media`: лимит размера + SSRF-защита (`tools/video/media.py`)

- Новое поле `Settings.max_media_bytes` (дефолт `52428800` = 50 МБ).
- `download_media(url, timeout=60, max_bytes=None)`: перед сетью валидировать URL:
  - схема только `http`/`https` (иначе `ValueError`);
  - хост не приватный/loopback/link-local: отклонять `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`, `fe80::/10`, а также литерал `localhost`. Резолв хоста в IP через `ipaddress`/`socket` для проверки (если хост — имя, проверяем по литералу `localhost` и, по возможности, по резолву; при ошибке резолва — пропускаем сетевой шаг с `ValueError`).
- Во время стрима считать записанные байты; при превышении `max_bytes` — прервать, удалить temp-файл, бросить `ValueError`.
- Сохранить существующее поведение очистки temp при любой ошибке (try/except → remove → raise, добавлено ранее).
- **Тесты:** oversize-ответ → обрыв, temp-файл отсутствует, исключение; URL со схемой `file://`/`ftp://` → `ValueError` без сети; хост `127.0.0.1`/`localhost`/`10.x` → `ValueError` без сети; валидный публичный URL в пределах cap → файл записан (respx).

### 1b. Apify async-run + polling (`tools/video/apify_client.py`)

- `run-sync-get-dataset-items` ограничен ~300с; для длинных прогонов — асинхронный режим.
- Новые поля: `Settings.apify_use_async` (bool, дефолт `True`), `Settings.apify_poll_interval` (сек, дефолт `5`).
- `ApifyClient.__init__(token, timeout=290, poll_interval=5)`.
- Новый метод `run_actor_async(actor_id, run_input) -> list[dict]`:
  - `POST /v2/acts/{actor_id}/runs?token=...` с `run_input` → получить `data.id` (runId) и `data.defaultDatasetId`;
  - опрашивать `GET /v2/actor-runs/{runId}?token=...` каждые `poll_interval` сек (через `asyncio.sleep`), пока `data.status` не станет терминальным; общий бюджет — `timeout`; при превышении → `[]`;
  - при `SUCCEEDED` → `GET /v2/datasets/{defaultDatasetId}/items?token=...` → список items (не список → `[]`);
  - при не-`SUCCEEDED` терминальном статусе (`FAILED`/`ABORTED`/`TIMED-OUT`) → `[]` (лог).
- `run_actor` (sync) остаётся; адаптеры выбирают метод по `settings.apify_use_async` (адаптеры получают флаг при конструировании или вызывают клиент-метод по флагу — см. план).
- Время в опросе — через инъектируемый `sleep`-параметр в методе (дефолт `asyncio.sleep`), чтобы тесты не ждали реально.
- **Тесты (respx, инъекция sleep):** запуск → статус `RUNNING` → `SUCCEEDED` → items; статус `FAILED` → `[]`; бесконечный `RUNNING` с маленьким бюджетом → `[]` (таймаут), без реального ожидания; не-список items → `[]`.

## Раздел 2 — Сверка схем адаптеров (verify-step, без кода сейчас)

Канонические `actor_id` оставляем (`streamers/youtube-scraper`, `clockworks/tiktok-scraper`). Нормализация полей (`viewCount`, `subtitles`, `playCount`, `webVideoUrl`, `mediaUrls`, `authorMeta`, `videoMeta`) — гипотезы из плана связки 3. **Без живого ответа адаптеры не трогаем** (гадание вредно). В `DEPLOY.md` — обязательный шаг: на живом `APIFY_TOKEN` прогнать оба актора, сверить фактические ключи ответа, точечно поправить `adapters/youtube.py`/`adapters/tiktok.py` при расхождении. Это единственный блокер, остающийся открытым в коде до живого запуска.

## Раздел 3 — Preflight (`bot/preflight.py` + `bot/main.py`)

- `check_environment(settings) -> list[str]`: возвращает список человекочитаемых предупреждений (не падает сам):
  - `ffmpeg` отсутствует в PATH (`shutil.which("ffmpeg") is None`) → предупреждение «видео-визуал и Whisper будут деградировать».
  - (Опц.) пустые видео-связанные ключи (`apify_token`) → предупреждение «видео-связки не будут работать».
  - Обязательные секреты (`OPENROUTER/PERPLEXITY/FIRECRAWL/TELEGRAM`) уже валидируются жёстко в `load_settings` (через `os.environ[...]`, KeyError при отсутствии) — preflight их не дублирует, но `main` ловит и логирует понятное сообщение при падении загрузки.
- `bot/main.py`: после `load_settings`, до `start_polling`, вызвать `check_environment(settings)` и залогировать каждое предупреждение через `logging.warning`. Не прерывать запуск (текстовые связки работают без ffmpeg/apify).
- **Тесты:** `check_environment` с замоканным `shutil.which`→None даёт ffmpeg-предупреждение; с доступным ffmpeg и заданным apify_token → пустой список (или без ffmpeg-предупреждения).

## Раздел 4 — Прод-критичные Minor (`bot/middleware.py`)

### 4a. Утечка `RateLimiter._events`

Проблема: `_events` — `defaultdict(deque)`; запись на пользователя живёт вечно, у замолчавших юзеров остаются «мёртвые» очереди (в т.ч. пустые после истечения окна) → медленный рост памяти.

Целевое поведение (чёткое и тестируемое): **очередь пользователя удаляется из словаря, как только она опустела после очистки окна**. Реализация в `allow`:
- читать через `self._events.get(user_id)` (НЕ автосоздавать на чтение);
- после `popleft`-очистки старых событий: если запрос разрешён — добавить событие и сохранить очередь (`self._events[user_id] = q`); если очередь после очистки пуста и новых событий нет — гарантировать отсутствие ключа (`self._events.pop(user_id, None)`).
- сохранить инвариант лимита: `len(q) >= per_min` → `False`, при этом усечённое окно сохраняется (ключ остаётся, пока в окне есть события).

Это устраняет накопление пустых очередей и рост от автосоздания на чтение. Полная фоновая чистка вечно-молчащих юзеров с одним старым событием — вне охвата (для DM-бота не требуется; ключ естественно обновляется при следующем сообщении).

**Тесты:** (1) юзер сделал запрос, окно истекло (now+61), повторный `allow` → в `_events` нет лишних/пустых ключей (ровно текущее активное окно); (2) чтение/проверка не создаёт ключи для не-отправлявших; (3) превышение лимита возвращает `False` и не теряет окно.

### 4b. None-guard `event.from_user`

В `ThrottleMiddleware.__call__`: если `event.from_user is None` (channel-post и т.п.) — пропустить throttle и сразу `return await handler(event, data)` (или вернуть None по политике; выбираем пропуск throttle, т.к. лимит per-user неприменим). **Тест:** событие-заглушка с `from_user=None` не бросает `AttributeError`.

## Раздел 5 — Docker

### `Dockerfile`
```
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# предзагрузка модели faster-whisper в образ (детерминированный холодный старт)
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('base')"
COPY . .
CMD ["python", "-m", "bot.main"]
```
Решение: **модель предзагружается на build** (а не при первом запросе) — предсказуемый старт ценой размера образа.

### `docker-compose.yml`
```
services:
  bot:
    build: .
    env_file: .env
    volumes:
      - ./data:/app/data        # персист SQLite между рестартами
    restart: unless-stopped
```
Примечание: путь БД станет `data/scout.sqlite3` — `Repository("scout.sqlite3")` в `main.py` поправить на путь из конфига/env (`DB_PATH`, дефолт `scout.sqlite3`; в compose — `data/scout.sqlite3`), чтобы volume персистил. Добавить `Settings.db_path` (дефолт `scout.sqlite3`).

### `.dockerignore`
```
.venv/
.git/
tests/
docs/
.superpowers/
*.sqlite3
__pycache__/
*.pyc
```

## Раздел 6 — Конфиг

Новые `Settings` (дефолты в конце dataclass): `max_media_bytes: int = 52428800`, `apify_poll_interval: int = 5`, `apify_use_async: bool = True`, `db_path: str = "scout.sqlite3"`. `config.yaml`: добавить под секцию `video`/новую — `max_media_bytes`, `apify_poll_interval`, `apify_use_async`; `db_path` — из env (`DB_PATH`) с дефолтом. Дефолт `model_vision` в `config.yaml` оставить vision-capable (`openai/gpt-4o`); сверка id — в чек-листе.

## Раздел 7 — Раннбук релиза (`docs/superpowers/DEPLOY.md`)

Markdown-документ:
- **Сборка/запуск:** `docker compose build`, заполнить `.env` (по `.env.example`), `docker compose up -d`, `docker compose logs -f`.
- **Чек-лист живой верификации (выполняет пользователь):**
  - все боевые ключи в `.env`; бот отвечает на `/start`;
  - L1 (факт) → ответ с источниками; L2 (видео) → анализ видео; L3 (видео+идеи) → многосоставный отчёт;
  - **сверить фактические Apify-схемы** YouTube/TikTok на живом токене и поправить адаптеры при расхождении (Раздел 2);
  - vision-модель (`model_vision`) принимает `image_url` data-URL сквозь OpenRouter;
  - SQLite персистится в volume между рестартами;
  - стоимость/лимиты вызовов под контролем.
- **Триггеры отката:** бот не отвечает на `/start`; массовые ошибки внешних API; превышение бюджета. Откат: `docker compose down` + предыдущий образ.

## Раздел 8 — Тестирование (TDD)

Юниты без сети/моделей/ffmpeg: media cap+SSRF (respx + проверка хоста до сети); Apify polling (respx + инъекция sleep); preflight (мок `shutil.which`); RateLimiter eviction + None-guard. Полный прогон зелёный под `-W error::DeprecationWarning`. Сборка Docker и живой smoke — пользователем по `DEPLOY.md` (нужен docker-демон и боевые ключи).

## Вне охвата

Webhook-режим (остаёмся на long-polling), миграция на Supabase/Postgres, CI/CD-пайплайн, метрики/алёртинг/healthcheck-эндпоинт. При необходимости — отдельные циклы.

## Открытые вопросы (не блокируют план)

- Точная стратегия eviction RateLimiter (per-call del vs фоновая чистка) — финализируется в плане; для DM-бота per-call del ключа при пустой очереди достаточно.
- Размер модели Whisper в образе (`base` по дефолту) vs качество/вес — настраивается `whisper_model`; для прода можно `small`.
