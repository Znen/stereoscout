# Агент-разведчик — Связка 3 (Видеоаналитика) — Design Spec

> Этап 2, итерация 1. Дата: 2026-06-29. Статус: одобрено к написанию плана.
> Предшествует: MVP (связки 1–2, `2026-06-29-scout-bot-mvp-architecture-design.md`). Следующее: связка 4 (полная «разведцепь» + генерация идей) — отдельный цикл.

## Цель

Добавить боту разбор видеоконтента из соцсетей: по запросу найти релевантные видео, получить транскрипт (нативные субтитры или локальный Whisper), описать визуал (кадры → vision-модель), синтезировать «хуки» и смыслы, вернуть результат в общий конвейер как обычный `ToolResult`. Архитектура открыта под добавление новых платформ.

## Охват итерации 1

**В охвате:**
- Реестр платформенных адаптеров; **две референсные платформы**: YouTube (нативные субтитры) и TikTok (через Whisper).
- Локальная транскрибация (`faster-whisper`).
- Визуальный анализ: извлечение кадров через `ffmpeg` → vision-модель через OpenRouter.
- Агент-обработчик: транскрипт + визуал → `hooks[]` + смыслы.
- Один **композитный** инструмент `analyze_videos` в существующем реестре.
- Переиспользование SQLite-кэша (TTL) для транскриптов/анализа.

**Вне охвата (следующие итерации / связка 4):**
- Адаптеры Instagram Reels, Reddit, X, Telegram (добавляются тонкими файлами-адаптерами без правки ядра).
- Полная «разведцепь» (видео → идеи → фактчек → 5 идей), уровень эскалации L3.
- Миграция хранилища на Supabase/Postgres.

## Глобальные ограничения (наследуются от MVP)

- Python 3.11+; весь сетевой I/O — async (`httpx.AsyncClient`).
- LLM — только через OpenRouter (OpenAI-совместимый SDK). Vision — vision-capable модель там же.
- Контракты между модулями — pydantic v2 модели из `core/models.py`.
- TDD: сначала падающий тест, затем минимальная реализация. Частые коммиты.
- Секреты — в `.env`; поведение — в `config/config.yaml`.
- Ядро бота (orchestrator/loop, assembler, bot/*) НЕ переписывается: видео встраивается как ещё один инструмент.

## Архитектура и структура модулей

Новый изолированный подпакет `tools/video/`. Результат — обычный `ToolResult`, поэтому assembler/delivery не меняются.

```
core/models.py            + VideoItem, VideoAnalysis (pydantic)
config/settings.py        + поля видео-конфига (см. «Конфиг»)
config/config.yaml        + секция video
llm/client.py             + роль "vision" (и опц. "processor"); поддержка image-контента
tools/video/
  __init__.py
  apify_client.py         async-клиент Apify (run-sync-get-dataset-items)
  adapters/
    __init__.py
    base.py               протокол PlatformAdapter + общий VideoItem-контракт
    youtube.py            YouTubeAdapter (provides_captions=True)
    tiktok.py             TikTokAdapter  (provides_captions=False)
    registry.py           name → adapter; resolve(platform)
  media.py                async-скачивание медиа во временный файл + очистка
  transcribe.py           протокол Transcriber + FasterWhisperTranscriber
  frames.py               extract_keyframes(media_path, n) через ffmpeg
  vision.py               analyze_frames(frames, llm) → визуальные заметки
  processor.py            process_video(item, deps) → VideoAnalysis (+кэш)
  tool.py                 AnalyzeVideosTool (name="analyze_videos")
tests/
  test_video_adapters.py
  test_video_transcribe.py
  test_video_frames.py
  test_video_vision.py
  test_video_processor.py
  test_video_tool.py
```

## Контракты данных (`core/models.py`)

```python
class VideoItem(BaseModel):
    platform: str
    video_id: str
    url: str
    download_url: str | None = None     # прямой mp4 для Whisper/кадров
    title: str = ""
    caption: str = ""
    views: int = 0
    author: str = ""
    duration: float | None = None       # секунды
    captions_text: str | None = None    # нативные субтитры (YouTube)

class VideoAnalysis(BaseModel):
    platform: str
    video_id: str
    url: str
    views: int = 0
    transcript: str = ""
    visual_notes: str = ""
    hooks: list[str] = Field(default_factory=list)
    meanings: str = ""
```

Имена/типы стабильны — модули общаются только через эти контракты.

## Платформенные адаптеры

`PlatformAdapter` (Protocol):

```python
class PlatformAdapter(Protocol):
    name: str                      # "youtube" | "tiktok" | ...
    provides_captions: bool        # есть ли нативные субтитры
    async def search(self, query: str, filters: dict) -> list[VideoItem]: ...
```

- Каждый адаптер инкапсулирует свой Apify-актор (id настраивается в конфиге) и **нормализует** сырой dataset-item в `VideoItem`. Consumers (processor/tool) о платформенных различиях не знают.
- `filters` (общий словарь): как минимум `max_videos`, `min_views`. Адаптер сам мапит на вход актора.
- **YouTubeAdapter** (`provides_captions=True`): заполняет `captions_text`, когда субтитры доступны → транскрайбер пропускается. `download_url` — на случай, если субтитров нет.
- **TikTokAdapter** (`provides_captions=False`): заполняет `download_url` (mp4); `captions_text=None` → используется Whisper.
- `registry.resolve(platform)` → адаптер; `registry.all()` → все (когда платформа не указана — дефолтный набор из конфига).

### Apify-клиент (`apify_client.py`)

Тонкий async-обёртка над Apify REST: запуск актора синхронно и получение items одним вызовом —
`POST https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items?token=...` с JSON-входом актора, ответ — массив items. Таймаут берётся из конфига. Сетевые ошибки прокидываются наверх (деградация — на уровне tool).

## Транскрибация (локальный Whisper)

`Transcriber` (Protocol): `async def transcribe(self, media_path: str) -> str`.

`FasterWhisperTranscriber`:
- модель грузится **лениво один раз** (синглтон на процесс); размер из `whisper_model` (дефолт `base`);
- прогон CPU-bound → `asyncio.to_thread(...)`;
- **тяжёлый семафор** (`asyncio.Semaphore(whisper_concurrency)`, дефолт 1) против OOM при параллельных видео;
- декодирование аудио из mp4 — через `ffmpeg`/PyAV (зависимость faster-whisper).

В processor транскрайбер вызывается **только** если `item.captions_text is None`; иначе берётся готовый текст субтитров.

В тестах подменяется фейковым `Transcriber` — реальная модель не загружается. Опциональный интеграционный тест с реальной моделью помечается и по умолчанию пропускается.

## Визуальный анализ (кадры → vision)

- `frames.extract_keyframes(media_path: str, n: int) -> list[bytes]`: `ffmpeg` через `subprocess` в `asyncio.to_thread`, N равномерно распределённых кадров (JPEG), `n = vision_frames` (дефолт 4). Сбой/отсутствие медиа → пустой список (визуал деградирует, не падает).
- `vision.analyze_frames(frames: list[bytes], llm) -> str`: кодирует кадры в data-URL (base64) и собирает сообщение с `image_url`-блоками, вызывает `llm.complete("vision", messages)`. Возвращает текстовые «визуальные заметки» (что на экране, текст-оверлеи, динамика). Пустой список кадров → пустые заметки (без вызова LLM).

### Расширение `LLMClient`

- В `Role` добавляются `"vision"` и `"processor"`; `_model_for` маппит на `model_vision` и `model_processor` соответственно. (`model_processor` в конфиге может указывать на ту же модель, что `model_assembler`.)
- `complete()` уже передаёт `messages` в OpenAI SDK как есть, поэтому vision-сообщение с `content`-массивом (`[{type:"text",...},{type:"image_url",image_url:{url:"data:image/jpeg;base64,..."}}]`) работает без иной правки. Изменение минимальное и обратносовместимое.

## Конвейер видео и композитный инструмент

`processor.process_video(item: VideoItem, deps) -> VideoAnalysis`:
1. **Кэш**: ключ `video:{platform}:{video_id}` в SQLite-`cache`; при попадании (в пределах TTL) — вернуть распарсенный `VideoAnalysis`, тяжёлые шаги пропустить.
2. **Транскрипт**: `item.captions_text` (YouTube) **или** `media.download(item.download_url)` → `Transcriber.transcribe(path)` (TikTok).
3. **Визуал**: по скачанному медиа → `extract_keyframes` → `analyze_frames`. (Если медиа не скачано/нет `download_url` — визуал пустой.)
4. **Синтез**: `llm.complete("processor", ...)` объединяет транскрипт + визуал → `hooks[]`, `meanings`, краткое резюме.
5. Сохранить `VideoAnalysis` в кэш; временные файлы удалить.

`AnalyzeVideosTool` (реализует протокол Tool из `tools/base.py`):
- `name = "analyze_videos"`;
- `parameters` (JSON-schema): `query` (required, string), `platform` (optional enum: youtube|tiktok), `max_videos` (optional int);
- `run(query, platform=None, max_videos=None)`:
  1. адаптер(ы): `registry.resolve(platform)` либо дефолтный набор;
  2. `search(query, filters)` с `min_views`/`max_videos` из конфига (топ-N по просмотрам);
  3. `process_video` по топ-N (последовательно либо ограниченно-параллельно под тяжёлым семафором);
  4. собрать **один** `ToolResult(source="video", content=<markdown по всем видео>, citations=[item.url ...], meta={"count": n, "platform": ...})`.

`content` — markdown: по каждому видео заголовок (платформа, просмотры, ссылка), хуки списком, смыслы, краткий транскрипт-экстракт. Дальше — штатный `assembler` синтезирует финальный отчёт; `delivery`/HTML-форматирование уже готовы (из MVP-фиксов).

## Интеграция с оркестратором, таймауты, конкуренция, UX

- `AnalyzeVideosTool` регистрируется в `ToolRegistry` рядом с Perplexity/Firecrawl (в `bot/main.py`). System-prompt оркестратора (`orchestrator/loop.py::_SYSTEM`) дополняется правилом: «нужны видео / ролики / тренды / соцсети → `analyze_videos`». Новый уровень эскалации **не вводится** (L3 — забота связки 4).
- **Эвристика видео-интента** `looks_like_video_intent(query) -> bool` (ключевые слова: видео, ролик, tiktok, youtube, shorts, reels, тренд(ы), соцсет…). При срабатывании в `bot/pipeline.handle_query`:
  - таймаут берётся `video_request_timeout` (дефолт 600с) вместо обычного `request_timeout`;
  - перед запуском отправляется **прогресс-сообщение** «Собираю и разбираю видео — это займёт пару минут…».
  - Быстрый текстовый путь (нет видео-интента) остаётся быстрым (прежний `request_timeout`).
- Тяжёлые шаги (Whisper, vision) сериализуются тяжёлым семафором, чтобы один видео-джоб не съел память/CPU и не задушил другие запросы (общий семафор конкуренции из MVP сохраняется).

## Кэширование

Переиспользуется существующий SQLite-`cache` (TTL) из `storage/repository.py`. Ключ — `video:{platform}:{video_id}`, значение — JSON-сериализованный `VideoAnalysis`. Повторный разбор того же видео не запускает Whisper/vision. Отдельной БД видео (Supabase) в этой итерации нет.

## Конфиг и зависимости

Новые поля `Settings` (+ загрузка из `.env`/`config.yaml`):

| Поле | Источник | Назначение / дефолт |
|------|----------|---------------------|
| `apify_token` | `.env` (`APIFY_TOKEN`) | доступ к Apify |
| `model_vision` | config.yaml | vision-capable модель OpenRouter |
| `model_processor` | config.yaml | синтез хуков/смыслов (можно = `model_assembler`) |
| `whisper_model` | config.yaml | размер faster-whisper (дефолт `base`) |
| `whisper_concurrency` | config.yaml | тяжёлый семафор (дефолт 1) |
| `vision_frames` | config.yaml | число кадров (дефолт 4) |
| `max_videos_per_request` | config.yaml | топ-N видео (дефолт 3) |
| `min_views` | config.yaml | порог фильтра просмотров (дефолт настраиваемый) |
| `video_request_timeout` | config.yaml | таймаут видео-пути (дефолт 600) |
| `actor_id` (на адаптер) | config.yaml | id Apify-актора платформы |

Зависимости: `faster-whisper` (Python); системный `ffmpeg` (на хосте). `.env.example` += `APIFY_TOKEN`. Позиционные/keyword-конструкторы `Settings` в тестах обновляются под новые поля (предпочтительно keyword — урок из MVP-фиксов).

## Обработка ошибок и деградация

- Каждое видео обрабатывается независимо: сбой скачивания / Whisper / кадров / vision → пропуск этого аспекта или этого видео, **без** падения инструмента.
- Сбой Apify-поиска → `analyze_videos` деградирует как остальные инструменты (loop ловит и продолжает: `[инструмент analyze_videos недоступен — пропуск]`).
- Нет подходящих видео → `ToolResult` с пометкой «по запросу видео не найдено», assembler честно об этом сообщает.
- Временные медиа-файлы всегда удаляются (try/finally), в т.ч. при ошибке.

## Тестирование (TDD)

Юнит-тесты с фейками, без реальной сети/модели/ffmpeg:
- `test_video_adapters.py` — respx-мок Apify; корректная нормализация item → `VideoItem` (YouTube с `captions_text`; TikTok с `download_url`).
- `test_video_transcribe.py` — фейковый `Transcriber`; processor вызывает его только при `captions_text is None`; при наличии субтитров — не вызывает.
- `test_video_frames.py` — проверка конструкции ffmpeg-команды / число кадров (subprocess замокан); пустой результат при отсутствии медиа.
- `test_video_vision.py` — фейк-LLM; пустые кадры → нет вызова, пустые заметки; кадры → собранное image-сообщение.
- `test_video_processor.py` — фейк-адаптер+транскрайбер+vision+LLM → корректный `VideoAnalysis`; **кэш**: второй вызов того же видео не запускает тяжёлые шаги.
- `test_video_tool.py` — сквозной прогон на фейках → `ToolResult` (content+citations); фильтр топ-N/`min_views`; деградация при сбое адаптера.
- Регистрация: `analyze_videos` доступен в `ToolRegistry`, оркестратор может его выбрать (loop уже generic).

## Deploy-блокеры (отложены — починить ДО боевого запуска связки 3, как в MVP)

1. Точные `actor_id` и вход/выход Apify-акторов YouTube и TikTok — сверить с актуальной документацией Apify; поправить нормализацию в адаптерах.
2. Наличие `ffmpeg` на хосте (для кадров и декода аудио).
3. Первый запуск/скачивание модели `faster-whisper` (вес модели, ~CPU/время прогрева).
4. Реальный id vision-модели в OpenRouter (vision-capable) + проверка формата image-контента сквозь шлюз.
5. Лимит синхронного вызова Apify (`run-sync-get-dataset-items`, ~300с) против числа/длительности видео — при превышении перейти на async-run + polling датасета.

## Открытые вопросы (не блокируют план)

- Дефолт `min_views`: идея упоминает «>1 млн», но для тестового охвата стартовый порог сделаем ниже и настраиваемым (уточнить при наполнении конфига).
- Стратегия выбора кадров: равномерно по длительности (итерация 1) vs scene-detection (позже).
