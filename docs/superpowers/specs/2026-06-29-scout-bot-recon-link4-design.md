# Агент-разведчик — Связка 4 (Полная «разведцепь») — Design Spec

> Этап 2, итерация 2. Дата: 2026-06-29. Статус: одобрено к написанию плана.
> Предшествует: MVP (связки 1–2) + связка 3 (видеоаналитика, `2026-06-29-scout-bot-video-link3-design.md`).

## Цель

Добавить боту детерминированную «разведцепь» для глобальных творческих запросов: от вирусного видеоконтента — к проверенным новым идеям. Цепь идёт фиксированным порядком (видео → смыслы → идеи-гипотезы → фактчек → 5 финальных идей → многосоставный отчёт). Финальный отчёт равнозначно содержит **аналитику видео** и **проверенные идеи**.

## Охват

**В охвате:**
- Новый уровень сложности **L3** (классификатор) + эвристика его определения.
- Отдельный детерминированный пайплайн `run_recon_chain` для L3 (L1/L2 остаются на свободном оркестраторе).
- 4 LLM-шага (смыслы → идеи-гипотезы → 5 финальных идей; фактчек через Perplexity между гипотезами и финалом).
- Переиспользование `AnalyzeVideosTool` (связка 3), `PerplexityTool` (связка 1), `assembler`-паттерна, кэша и доставки.
- Многосоставный `FinalReport` на выходе.

**Вне охвата:**
- Новые внешние сервисы (используются уже боевые Perplexity/OpenRouter и `analyze_videos`).
- Параллельный/итеративный поиск идей, ранжирование сверх фиксированных шагов (YAGNI).
- Изменение свободного оркестратора L1/L2.

## Глобальные ограничения (наследуются)

- Python 3.11+; весь сетевой I/O async; CPU-bound (через `analyze_videos`) — уже обёрнут в связке 3.
- LLM — только через OpenRouter (OpenAI-совместимый SDK).
- Контракты — pydantic v2 в `core/models.py`; имена/типы стабильны.
- TDD: сначала падающий тест, затем минимальная реализация. Частые коммиты.
- Секреты в `.env`, поведение в `config/config.yaml`.
- Ядро (orchestrator/loop, assembler, bot/delivery, bot/middleware, tools/*) НЕ переписывается. `recon.py` — единственный новый координатор.
- Новые поля `Settings` — с дефолтами в конце dataclass (не ломать позиционные конструкторы в тестах).
- Запуск тестов: `./.venv/Scripts/python.exe -m pytest`. Тесты не ходят в сеть/не грузят модели — всё через фейки.

## Архитектура и поток

L3-запрос идёт мимо свободного tool-calling loop в детерминированную цепь. Выход — обычный `FinalReport`, поэтому delivery/кэш/доставка работают без изменений.

```
classify(query) → L1 | L2 | L3
  L1/L2 → run_orchestration (свободный loop, как есть)
  L3    → run_recon_chain(query, deps):
            1. analyze_videos (связка 3)        → видео-аналитика (хуки/смыслы/транскрипты)
            2. LLM "meanings"   → базовые смыслы/паттерны темы
            3. LLM "ideate"     → идеи-гипотезы + проверяемые утверждения
            4. perplexity_search(утверждения)   → фактчек + источники
            5. LLM "final_ideas"→ idea_count финальных идей с учётом фактчека
            6. assemble_recon   → многосоставный FinalReport (аналитика + идеи)
```

## Структура модулей

```
orchestrator/recon.py        run_recon_chain(query, deps) -> FinalReport; по async-функции на шаг
orchestrator/classifier.py   + L3 в classify (видео-интент + идеа-слова) + хелпер looks_like_idea_intent
core/models.py               + Idea, ReconData (внутренние контракты шагов)
llm/client.py                + роли "meanings", "ideate", "final_ideas" в Role/_model_for
config/settings.py           + model_ideation, idea_count, recon_request_timeout
config/config.yaml           + model_ideation + секция recon
bot/pipeline.py              роутинг L3 → run_recon_chain (таймаут recon_request_timeout)
bot/handlers.py              прогресс-сообщение для L3
tests/test_recon_*.py        по шагу + цепь целиком + классификатор + роутинг + деградация
```

Ядро не переписывается. `recon.py` координирует уже готовые компоненты — это его единственная ответственность.

## Контракты данных (`core/models.py`)

```python
class Idea(BaseModel):
    title: str
    rationale: str = ""          # почему сработает (из смыслов/хуков)
    sources: list[str] = Field(default_factory=list)  # пруфы из фактчека, если есть

class ReconData(BaseModel):      # внутреннее состояние цепи
    query: str
    video_md: str = ""           # из analyze_videos ToolResult.content
    video_sources: list[str] = Field(default_factory=list)
    meanings: str = ""
    hypotheses: list[str] = Field(default_factory=list)  # идеи-гипотезы (шаг 3)
    claims: list[str] = Field(default_factory=list)      # проверяемые утверждения (шаг 3)
    factcheck_md: str = ""       # результат Perplexity
    factcheck_sources: list[str] = Field(default_factory=list)
    ideas: list[Idea] = Field(default_factory=list)      # финальные (шаг 5)
```

Выход цепи — `FinalReport(summary, body_md, sources)` (как L1/L2), поэтому доставка/кэш не меняются.

## Шаги цепи (`orchestrator/recon.py`)

Каждый шаг — отдельная async-функция, тестируемая независимо с фейками.

- `_collect_videos(query, deps) -> tuple[str, list[str]]` — вызывает `AnalyzeVideosTool.run(query)` из реестра (`deps.registry.get("analyze_videos")`); возвращает `(ToolResult.content, ToolResult.citations)`. Пустой/сбойный результат → `("", [])` (деградация, см. ниже).
- `_study_meanings(data: ReconData, llm) -> str` — роль `"meanings"`: из `video_md` (или из запроса, если видео нет) извлечь базовые смыслы/паттерны/почему тема заходит. Возвращает текст.
- `_generate_hypotheses(data: ReconData, llm) -> tuple[list[str], list[str]]` — роль `"ideate"`: вернуть строгий JSON `{"hypotheses": [...], "claims": [...]}` — идеи-гипотезы и фактические утверждения для проверки. Защитный парсинг (как `processor._synthesize` связки 3): битый JSON → `([], [])`.
- `_factcheck(claims: list[str], deps) -> tuple[str, list[str]]` — если `claims` пуст → `("", [])`; иначе склеивает утверждения в один запрос, вызывает `PerplexityTool.run(query=...)` из реестра, возвращает `(content, citations)`. Сбой → `("", [])`.
- `_final_ideas(data: ReconData, llm, count: int) -> list[Idea]` — роль `"final_ideas"`: ровно `count` (деф. `idea_count`=5) идей с `title`, `rationale`, `sources`. Строгий JSON `{"ideas": [{"title","rationale","sources"}]}`; защитный парсинг → `[]`. Если модель вернула больше/меньше — срез/как есть (не падать).
- `assemble_recon(data: ReconData) -> FinalReport` — собирает markdown с разделами: «🎬 Аналитика видео», «🧠 Смыслы и паттерны», «✅ Проверка фактов» (с источниками), «💡 Идеи» (нумерованные, с rationale и пруфами). `summary` — краткая выжимка (первые значимые строки, усечение как в assembler связки 3). `sources` = `video_sources + factcheck_sources` (дедуп с сохранением порядка).

`run_recon_chain(query, deps) -> FinalReport` — последовательно выполняет шаги, наполняя `ReconData`, и возвращает `assemble_recon(data)`. Никакого свободного tool-calling.

## Конфиг и модели

Новые поля `Settings` (дефолты в конце dataclass):

| Поле | Источник | Назначение / дефолт |
|------|----------|---------------------|
| `model_ideation` | config.yaml | модель для шагов meanings/ideate/final_ideas. Если `model_ideation` в config.yaml не задан — `load_settings` подставляет значение `model_assembler` (резолвится при загрузке, не пустая строка) |
| `idea_count` | config.yaml (`recon.idea_count`) | число финальных идей (деф. 5) |
| `recon_request_timeout` | config.yaml (`recon.request_timeout`) | таймаут всей цепи (деф. 900с — длиннее видео-пути: analyze_videos + 4 LLM + фактчек) |

`config.yaml`: top-level `model_ideation` + секция `recon: { idea_count: 5, request_timeout: 900 }`.

LLM-роли: `Role` расширяется на `"meanings"`, `"ideate"`, `"final_ideas"`; `_model_for` маппит все три на `model_ideation` (минимальное расширение, как в связке 3 для vision/processor).

## Интеграция и UX

- `orchestrator/classifier.py`:
  - `classify(query, settings) -> Literal["L1","L2","L3"]`. Новое правило: **L3, если** `looks_like_video_intent(query)` (из связки 3) **и** `looks_like_idea_intent(query)` (новый хелпер: ключевые слова идеи/придумай/сгенерируй/стратег/контент-план/что снять/хуки/виральн/вирусн). Иначе — прежняя логика L1/L2.
  - Порядок: проверка L3 первой; если не L3 — текущая длина/`?`-эвристика даёт L1/L2.
- `core/models.py`: `ResearchRequest.level: Literal["L1","L2","L3"]`.
- `bot/pipeline.handle_query`: если `req.level == "L3"` → `run_recon_chain(req.query, deps)` с таймаутом `recon_request_timeout`; иначе текущая ветка (video_request_timeout / request_timeout). Кэш-проверка `get_cached` остаётся первой; цепь возвращает `FinalReport`, который `save` кэширует штатно.
- `bot/handlers.py`: при `level == "L3"` прогресс-сообщение «Запускаю полную разведку: видео → смыслы → идеи → проверка фактов. Это займёт несколько минут…». (Существующая видео-ветка прогресса остаётся для L2-видео.)

## Обработка ошибок и деградация

- Нет видео (`analyze_videos` пуст) → цепь не падает: `meanings`/`ideate` работают по запросу, отчёт помечает «видео по теме не найдено — идеи на общих основаниях».
- Фактчек упал/пуст (нет claims или сбой Perplexity) → финальные идеи генерируются без пруфов; раздел «Проверка фактов» помечает «недоступно/нет проверяемых утверждений».
- Любой шаг генерации с битым/пустым JSON → защитный парсинг даёт пустой результат, цепь продолжается; `assemble_recon` честно отражает пробелы.
- Вся цепь обёрнута внешним `recon_request_timeout` в `handle_query` (как видео-путь).

## Тестирование (TDD)

Юнит-тесты с фейками (фейк-LLM, ветвящийся по роли; фейк-инструменты из реестра), без сети/моделей:
- `test_recon_steps.py` — `_study_meanings` (использует video_md); `_generate_hypotheses` (парсит JSON в hypotheses+claims; битый JSON → ([],[])); `_factcheck` (пустые claims → ("",[]); непустые → дёргает Perplexity, собирает citations); `_final_ideas` (ровно idea_count Idea; защитный парсинг → []); `assemble_recon` (все разделы, дедуп источников).
- `test_classifier_l3.py` — L3 при видео-интент+идеа-слова; видео-без-идей → L2; идеи-без-видео → L1/L2; обычный факт → L1.
- `test_recon_chain.py` — `run_recon_chain` на фейках → `FinalReport` со всеми блоками и объединёнными источниками; кэшируемость (возвращает валидный FinalReport).
- `test_recon_degradation.py` — нет видео; фактчек упал; пустые идеи.
- `test_recon_routing.py` — `handle_query` при L3 зовёт `run_recon_chain` (не `run_orchestration`); L1/L2 — наоборот (identity-моки).
- `llm/client` — `_model_for` для новых ролей → `model_ideation`.

## Deploy-блокеры (отложены)

Наследуются от связки 3 (Apify-акторы, ffmpeg, faster-whisper, vision-id, лимит sync-Apify, cap скачивания) — цепь использует тот же `analyze_videos`. Своих новых рантайм-блокеров у связки 4 нет: Perplexity и OpenRouter уже боевые в MVP.

## Открытые вопросы (не блокируют план)

- Тексты системных промптов ролей meanings/ideate/final_ideas — финализируются при имплементации (черновики в `06_prompts.md`).
- Дефолт `model_ideation` = `model_assembler` (сильная модель для креатива); при необходимости развести в config.yaml.
