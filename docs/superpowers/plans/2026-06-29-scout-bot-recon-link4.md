# Связка 4 — Разведцепь (L3) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Добавить детерминированную «разведцепь» уровня L3: глобальный творческий запрос → `analyze_videos` (связка 3) → смыслы → идеи-гипотезы → фактчек (Perplexity) → N финальных идей → многосоставный `FinalReport`.

**Architecture:** L3-запросы маршрутизируются мимо свободного оркестратора в новый модуль `orchestrator/recon.py::run_recon_chain`, который детерминированно вызывает уже готовые компоненты (AnalyzeVideosTool, PerplexityTool, LLM с новыми ролями) и собирает обычный `FinalReport`. Delivery/кэш/middleware не меняются.

**Tech Stack:** Python 3.11+, async; OpenRouter (OpenAI-совместимый SDK) для LLM-шагов; pydantic v2 контракты. Тесты: pytest, pytest-asyncio. Всё внешнее мокается фейками — без сети.

## Global Constraints

- Python **3.11+**; весь сетевой I/O async.
- LLM — только через OpenRouter (`llm.complete(role, messages)`). Никаких прямых вызовов.
- Контракты — pydantic v2 в `core/models.py`. Имена/типы менять нельзя.
- TDD: сначала падающий тест, затем минимальная реализация. Частые коммиты.
- Секреты в `.env`, поведение в `config/config.yaml`.
- Ядро НЕ переписывается (orchestrator/loop, assembler, bot/delivery, bot/middleware, tools/*). `orchestrator/recon.py` — единственный новый координатор.
- Новые поля `Settings` добавляются **с дефолтами в конце dataclass** (после полей связки 3), чтобы не ломать существующие позиционные `Settings(...)` в тестах.
- Запуск тестов: `./.venv/Scripts/python.exe -m pytest`.
- Тесты не ходят в сеть и не грузят модели — фейк-LLM (ветвится по роли), фейк-инструменты из реестра.
- Защитный JSON-парсинг в шагах генерации (битый/пустой ответ не роняет цепь) — паттерн как в `tools/video/processor.py::_synthesize`.

## File Structure

```
config/settings.py           + model_ideation, idea_count, recon_request_timeout (дефолты в конце)
config/config.yaml           + model_ideation + секция recon
core/models.py               + Idea, ReconData; ResearchRequest.level → L3
llm/client.py                + роли "meanings","ideate","final_ideas" → model_ideation
orchestrator/classifier.py   + looks_like_idea_intent; classify → L1|L2|L3
orchestrator/recon.py        НОВЫЙ: _collect_videos, _study_meanings, _generate_hypotheses,
                             _factcheck, _final_ideas, assemble_recon, run_recon_chain
bot/pipeline.py              роутинг L3 → run_recon_chain (таймаут recon_request_timeout)
bot/handlers.py              прогресс-сообщение для L3
tests/...                    по шагу + классификатор + цепь + деградация + роутинг
```

Все шаговые функции живут в одном `orchestrator/recon.py` (Tasks 5–10 последовательно дополняют его; каждая функция изолирована и тестируется отдельно).

---

### Task 1: Конфиг разведцепи

**Files:**
- Modify: `config/settings.py`
- Modify: `config/config.yaml`
- Test: `tests/test_settings_recon.py`

**Interfaces:**
- Produces: новые поля `Settings` (с дефолтами): `model_ideation: str = ""`, `idea_count: int = 5`, `recon_request_timeout: int = 900`. `load_settings`: `model_ideation` берётся из `cfg["model_ideation"]`, а если пусто/нет — подставляется значение `model_assembler`; `idea_count`/`recon_request_timeout` — из секции `recon`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_settings_recon.py
from config.settings import load_settings


def _write(tmp_path, with_ideation: bool):
    cfg = tmp_path / "config.yaml"
    ideation_line = "model_ideation: mi\n" if with_ideation else ""
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "model_vision: mv\nmodel_processor: mp\n" + ideation_line +
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n"
        "recon:\n  idea_count: 7\n  request_timeout: 850\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\n",
        encoding="utf-8",
    )
    return str(cfg), str(env)


def test_recon_settings_loaded(tmp_path):
    cfg, env = _write(tmp_path, with_ideation=True)
    s = load_settings(cfg, env)
    assert s.model_ideation == "mi"
    assert s.idea_count == 7
    assert s.recon_request_timeout == 850


def test_model_ideation_defaults_to_assembler(tmp_path):
    cfg, env = _write(tmp_path, with_ideation=False)
    s = load_settings(cfg, env)
    assert s.model_ideation == "ma"  # пусто в конфиге → берём model_assembler
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_settings_recon.py -v`
Expected: FAIL (AttributeError: 'Settings' object has no attribute 'model_ideation').

- [ ] **Step 3: Add fields to Settings (defaults, at the very end of the dataclass)**

В `config/settings.py` добавить после последнего существующего поля (`apify_timeout: int = 290`):

```python
    model_ideation: str = ""
    idea_count: int = 5
    recon_request_timeout: int = 900
```

- [ ] **Step 4: Populate in load_settings**

В `config/settings.py`, внутри `return Settings(...)`, после `apify_timeout=...,` добавить:

```python
        model_ideation=(cfg.get("model_ideation") or cfg.get("model_assembler", "")),
        idea_count=int(cfg.get("recon", {}).get("idea_count", 5)),
        recon_request_timeout=int(cfg.get("recon", {}).get("request_timeout", 900)),
```

- [ ] **Step 5: Update config.yaml**

В `config/config.yaml` добавить top-level и секцию:

```yaml
model_ideation: "openai/gpt-4o"
recon:
  idea_count: 5
  request_timeout: 900
```

- [ ] **Step 6: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_settings_recon.py -v`
Expected: PASS

- [ ] **Step 7: Verify full suite still green**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: все прежние тесты проходят.

- [ ] **Step 8: Commit**

```bash
git add config/settings.py config/config.yaml tests/test_settings_recon.py
git commit -m "feat(recon): config fields model_ideation/idea_count/recon_request_timeout"
```

---

### Task 2: Контракты Idea / ReconData + уровень L3

**Files:**
- Modify: `core/models.py`
- Test: `tests/test_recon_models.py`

**Interfaces:**
- Produces: `core.models.Idea(title, rationale="", sources=[])`; `core.models.ReconData(query, video_md="", video_sources=[], meanings="", hypotheses=[], claims=[], factcheck_md="", factcheck_sources=[], ideas=[])`; `ResearchRequest.level` теперь `Literal["L1","L2","L3"]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_models.py
from core.models import Idea, ReconData, ResearchRequest


def test_idea_defaults():
    i = Idea(title="Сделать челлендж")
    assert i.rationale == ""
    assert i.sources == []


def test_recon_data_defaults():
    d = ReconData(query="тренды для рилс")
    assert d.video_md == ""
    assert d.hypotheses == []
    assert d.claims == []
    assert d.ideas == []


def test_research_request_accepts_l3():
    r = ResearchRequest(user_id=1, chat_id=1, query="q", level="L3")
    assert r.level == "L3"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_models.py -v`
Expected: FAIL (ImportError: cannot import name 'Idea'; и ValidationError на level="L3").

- [ ] **Step 3: Add models and extend level**

В `core/models.py` изменить поле `level` в `ResearchRequest`:

```python
    level: Literal["L1", "L2", "L3"]
```

и добавить в конец файла:

```python
class Idea(BaseModel):
    title: str
    rationale: str = ""
    sources: list[str] = Field(default_factory=list)


class ReconData(BaseModel):
    query: str
    video_md: str = ""
    video_sources: list[str] = Field(default_factory=list)
    meanings: str = ""
    hypotheses: list[str] = Field(default_factory=list)
    claims: list[str] = Field(default_factory=list)
    factcheck_md: str = ""
    factcheck_sources: list[str] = Field(default_factory=list)
    ideas: list[Idea] = Field(default_factory=list)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_models.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: no regressions (расширение Literal обратносовместимо).

- [ ] **Step 6: Commit**

```bash
git add core/models.py tests/test_recon_models.py
git commit -m "feat(recon): Idea/ReconData contracts and L3 level"
```

---

### Task 3: LLM-роли разведцепи

**Files:**
- Modify: `llm/client.py`
- Test: `tests/test_llm_recon_roles.py`

**Interfaces:**
- Consumes: `Settings.model_ideation`.
- Produces: `Role` расширен `"meanings"`, `"ideate"`, `"final_ideas"`; `_model_for` маппит все три на `model_ideation`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_llm_recon_roles.py
from config.settings import Settings
from llm.client import LLMClient


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_ideation="mi")


def test_model_for_recon_roles():
    c = LLMClient(_s())
    assert c._model_for("meanings") == "mi"
    assert c._model_for("ideate") == "mi"
    assert c._model_for("final_ideas") == "mi"
    assert c._model_for("assembler") == "ma"  # прежние роли не сломаны
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_llm_recon_roles.py -v`
Expected: FAIL (KeyError для "meanings" в `_model_for`).

- [ ] **Step 3: Extend Role and _model_for**

В `llm/client.py` заменить строку `Role = ...` на:

```python
Role = Literal["orchestrator", "assembler", "vision", "processor", "meanings", "ideate", "final_ideas"]
```

и в `_model_for` добавить три записи в словарь (после `"processor": ...`):

```python
            "meanings": self._settings.model_ideation,
            "ideate": self._settings.model_ideation,
            "final_ideas": self._settings.model_ideation,
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_llm_recon_roles.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add llm/client.py tests/test_llm_recon_roles.py
git commit -m "feat(recon): LLM roles meanings/ideate/final_ideas"
```

---

### Task 4: Классификатор L3

**Files:**
- Modify: `orchestrator/classifier.py`
- Test: `tests/test_classifier_l3.py`

**Interfaces:**
- Consumes: `looks_like_video_intent` (существует).
- Produces: `looks_like_idea_intent(query: str) -> bool`; `classify(query, settings) -> Literal["L1","L2","L3"]` (L3 = видео-интент И идеа-интент; иначе прежняя логика).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_classifier_l3.py
from config.settings import Settings
from orchestrator.classifier import classify, looks_like_idea_intent


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2)


def test_idea_intent_detection():
    assert looks_like_idea_intent("придумай идеи для роликов") is True
    assert looks_like_idea_intent("сделай контент-план") is True
    assert looks_like_idea_intent("сколько стоит айфон") is False


def test_l3_requires_video_and_idea_intent():
    # видео + идеи → L3
    assert classify("разбери тренды в тиктоке и придумай идеи для роликов", _s()) == "L3"


def test_video_without_idea_is_not_l3():
    # видео без идей → не L3 (длинный запрос → L2 по длине, или L1)
    assert classify("что в тренде на тикток", _s()) in ("L1", "L2")


def test_idea_without_video_is_not_l3():
    assert classify("придумай мне идеи для бизнеса", _s()) in ("L1", "L2")


def test_plain_fact_is_l1():
    assert classify("столица Франции", _s()) == "L1"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_classifier_l3.py -v`
Expected: FAIL (ImportError: cannot import name 'looks_like_idea_intent').

- [ ] **Step 3: Add idea heuristic and L3 in classify**

В `orchestrator/classifier.py` изменить сигнатуру и тело `classify`, и добавить хелпер. Заменить функцию `classify` на:

```python
def classify(query: str, settings: Settings) -> Literal["L1", "L2", "L3"]:
    q = query.strip()
    if looks_like_video_intent(q) and looks_like_idea_intent(q):
        return "L3"
    if len(q) >= settings.long_query_chars:
        return "L2"
    if q.count("?") >= settings.multi_question_marks:
        return "L2"
    return "L1"
```

(обновить аннотацию импорта при необходимости; `Literal` уже импортирован.)

В конец файла добавить:

```python
_IDEA_HINTS = (
    "иде", "придумай", "придумать", "сгенерируй", "сгенерир", "стратег",
    "контент-план", "контент план", "что снять", "хук", "виральн", "вирусн",
    "концепт", "сценари",
)


def looks_like_idea_intent(query: str) -> bool:
    q = query.lower()
    return any(hint in q for hint in _IDEA_HINTS)
```

> Примечание: префикс `"иде"` ловит «идея/идеи/идею/идеями»; `"хук"` — «хук/хуки/хуков».

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_classifier_l3.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: no regressions (существующие тесты classify дают L1/L2 на не-идейных запросах).

- [ ] **Step 6: Commit**

```bash
git add orchestrator/classifier.py tests/test_classifier_l3.py
git commit -m "feat(recon): L3 classification (video + idea intent)"
```

---

### Task 5: recon.py — сбор видео и смыслы

**Files:**
- Create: `orchestrator/recon.py`
- Test: `tests/test_recon_meanings.py`

**Interfaces:**
- Consumes: `Deps` (из `bot.pipeline`: `.registry.get(name)`, `.llm`); `AnalyzeVideosTool.run(query) -> ToolResult`; `core.models.ReconData`.
- Produces:
  - `orchestrator.recon._collect_videos(query: str, deps) -> tuple[str, list[str]]` — `("", [])` если видео нет/ошибка, иначе `(content, citations)`.
  - `orchestrator.recon._study_meanings(data: ReconData, llm) -> str`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_meanings.py
import pytest
from core.models import ReconData, ToolResult
from orchestrator import recon


class FakeRegistry:
    def __init__(self, tool):
        self._tool = tool
    def get(self, name):
        return self._tool


class FakeVideoTool:
    def __init__(self, result):
        self._result = result
    async def run(self, query):
        return self._result


class FakeDeps:
    def __init__(self, registry, llm=None):
        self.registry = registry
        self.llm = llm


class MeaningsLLM:
    async def complete(self, role, messages, tools=None):
        assert role == "meanings"
        return {"content": "смыслы: тренд на короткие хуки", "tool_calls": None}


@pytest.mark.asyncio
async def test_collect_videos_returns_content_and_sources():
    tool = FakeVideoTool(ToolResult(source="video", content="VID", citations=["http://y/a"]))
    deps = FakeDeps(FakeRegistry(tool))
    content, sources = await recon._collect_videos("тренды", deps)
    assert content == "VID"
    assert sources == ["http://y/a"]


@pytest.mark.asyncio
async def test_collect_videos_empty_when_no_citations():
    tool = FakeVideoTool(ToolResult(source="video", content="По запросу видео не найдено.", citations=[]))
    deps = FakeDeps(FakeRegistry(tool))
    assert await recon._collect_videos("тренды", deps) == ("", [])


@pytest.mark.asyncio
async def test_collect_videos_degrades_on_error():
    class BoomTool:
        async def run(self, query):
            raise RuntimeError("apify down")
    deps = FakeDeps(FakeRegistry(BoomTool()))
    assert await recon._collect_videos("тренды", deps) == ("", [])


@pytest.mark.asyncio
async def test_study_meanings_uses_llm():
    data = ReconData(query="тренды", video_md="VID")
    out = await recon._study_meanings(data, MeaningsLLM())
    assert "тренд" in out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_meanings.py -v`
Expected: FAIL (ModuleNotFoundError: orchestrator.recon).

- [ ] **Step 3: Create recon.py with the two functions**

`orchestrator/recon.py`:

```python
import json
import logging

from core.models import FinalReport, Idea, ReconData

logger = logging.getLogger(__name__)

_MEANINGS_SYSTEM = (
    "Ты — аналитик контента. По данным о видео (транскрипты, хуки, метаданные) "
    "выдели базовые смыслы темы, повторяющиеся паттерны и почему это заходит "
    "аудитории. Кратко, по делу, без воды."
)


async def _collect_videos(query: str, deps) -> tuple[str, list[str]]:
    try:
        tool = deps.registry.get("analyze_videos")
        result = await tool.run(query)
    except Exception as exc:  # noqa: BLE001 — деградация: цепь продолжается без видео
        logger.warning("recon: analyze_videos failed: %s", exc)
        return "", []
    if not result.citations:
        return "", []
    return result.content, list(result.citations)


async def _study_meanings(data: ReconData, llm) -> str:
    source = data.video_md or f"Видео по теме не найдено. Запрос: {data.query}"
    msg = await llm.complete("meanings", [
        {"role": "system", "content": _MEANINGS_SYSTEM},
        {"role": "user", "content": source},
    ])
    return msg.get("content") or ""
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_meanings.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add orchestrator/recon.py tests/test_recon_meanings.py
git commit -m "feat(recon): collect videos + study meanings steps"
```

---

### Task 6: recon.py — генерация гипотез и проверяемых утверждений

**Files:**
- Modify: `orchestrator/recon.py`
- Test: `tests/test_recon_hypotheses.py`

**Interfaces:**
- Consumes: `ReconData`.
- Produces: `orchestrator.recon._generate_hypotheses(data: ReconData, llm) -> tuple[list[str], list[str]]` — `(hypotheses, claims)`; битый JSON → `([], [])`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_hypotheses.py
import json
import pytest
from core.models import ReconData
from orchestrator import recon


class IdeateLLM:
    def __init__(self, payload):
        self._payload = payload
    async def complete(self, role, messages, tools=None):
        assert role == "ideate"
        return {"content": self._payload, "tool_calls": None}


@pytest.mark.asyncio
async def test_generate_hypotheses_parses_json():
    payload = json.dumps({"hypotheses": ["челлендж", "до/после"], "claims": ["X выросло на 30%"]})
    data = ReconData(query="q", meanings="смыслы")
    hyps, claims = await recon._generate_hypotheses(data, IdeateLLM(payload))
    assert hyps == ["челлендж", "до/после"]
    assert claims == ["X выросло на 30%"]


@pytest.mark.asyncio
async def test_generate_hypotheses_bad_json_degrades():
    data = ReconData(query="q")
    hyps, claims = await recon._generate_hypotheses(data, IdeateLLM("не json"))
    assert hyps == []
    assert claims == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_hypotheses.py -v`
Expected: FAIL (AttributeError: module 'orchestrator.recon' has no attribute '_generate_hypotheses').

- [ ] **Step 3: Implement**

В `orchestrator/recon.py` добавить системный промпт-константу (рядом с `_MEANINGS_SYSTEM`):

```python
_IDEATE_SYSTEM = (
    "На основе смыслов и данных о видео предложи идеи-гипотезы для нового контента "
    "и выдели фактические утверждения, которые стоит проверить. Верни строго JSON "
    '{"hypotheses": ["..."], "claims": ["..."]} без пояснений.'
)
```

и функцию:

```python
async def _generate_hypotheses(data: ReconData, llm) -> tuple[list[str], list[str]]:
    user = f"Запрос: {data.query}\n\nСмыслы:\n{data.meanings}\n\nВидео:\n{data.video_md}"
    msg = await llm.complete("ideate", [
        {"role": "system", "content": _IDEATE_SYSTEM},
        {"role": "user", "content": user},
    ])
    raw = msg.get("content") or "{}"
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        parsed = {}
    hyps = parsed.get("hypotheses")
    claims = parsed.get("claims")
    return (
        hyps if isinstance(hyps, list) else [],
        claims if isinstance(claims, list) else [],
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_hypotheses.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add orchestrator/recon.py tests/test_recon_hypotheses.py
git commit -m "feat(recon): generate hypotheses and verifiable claims"
```

---

### Task 7: recon.py — фактчек через Perplexity

**Files:**
- Modify: `orchestrator/recon.py`
- Test: `tests/test_recon_factcheck.py`

**Interfaces:**
- Consumes: `Deps.registry.get("perplexity_search")`; `PerplexityTool.run(query) -> ToolResult`.
- Produces: `orchestrator.recon._factcheck(claims: list[str], deps) -> tuple[str, list[str]]` — пустые claims → `("", [])`; иначе склейка claims в один запрос → Perplexity; сбой → `("", [])`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_factcheck.py
import pytest
from core.models import ToolResult
from orchestrator import recon


class FakeRegistry:
    def __init__(self, tool):
        self._tool = tool
    def get(self, name):
        assert name == "perplexity_search"
        return self._tool


class FakePerplexity:
    def __init__(self, result):
        self._result = result
        self.last_query = None
    async def run(self, query):
        self.last_query = query
        return self._result


class FakeDeps:
    def __init__(self, registry):
        self.registry = registry


@pytest.mark.asyncio
async def test_factcheck_empty_claims_skips():
    deps = FakeDeps(FakeRegistry(FakePerplexity(ToolResult(source="perplexity", content="x"))))
    assert await recon._factcheck([], deps) == ("", [])


@pytest.mark.asyncio
async def test_factcheck_calls_perplexity_and_collects_sources():
    pplx = FakePerplexity(ToolResult(source="perplexity", content="проверено",
                                     citations=["http://a", "http://b"]))
    deps = FakeDeps(FakeRegistry(pplx))
    md, sources = await recon._factcheck(["claim1", "claim2"], deps)
    assert md == "проверено"
    assert sources == ["http://a", "http://b"]
    assert "claim1" in pplx.last_query and "claim2" in pplx.last_query


@pytest.mark.asyncio
async def test_factcheck_degrades_on_error():
    class Boom:
        async def run(self, query):
            raise RuntimeError("pplx down")
    deps = FakeDeps(FakeRegistry(Boom()))
    assert await recon._factcheck(["claim"], deps) == ("", [])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_factcheck.py -v`
Expected: FAIL (AttributeError: no attribute '_factcheck').

- [ ] **Step 3: Implement**

В `orchestrator/recon.py` добавить:

```python
async def _factcheck(claims: list[str], deps) -> tuple[str, list[str]]:
    if not claims:
        return "", []
    query = "Проверь достоверность утверждений:\n" + "\n".join(f"- {c}" for c in claims)
    try:
        tool = deps.registry.get("perplexity_search")
        result = await tool.run(query)
    except Exception as exc:  # noqa: BLE001 — деградация: идеи без пруфов
        logger.warning("recon: factcheck failed: %s", exc)
        return "", []
    return result.content, list(result.citations)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_factcheck.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add orchestrator/recon.py tests/test_recon_factcheck.py
git commit -m "feat(recon): Perplexity fact-check step"
```

---

### Task 8: recon.py — финальные идеи

**Files:**
- Modify: `orchestrator/recon.py`
- Test: `tests/test_recon_final_ideas.py`

**Interfaces:**
- Consumes: `ReconData`, `core.models.Idea`.
- Produces: `orchestrator.recon._final_ideas(data: ReconData, llm, count: int) -> list[Idea]` — строгий JSON `{"ideas":[{"title","rationale","sources"}]}`; срез до `count`; битый JSON → `[]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_final_ideas.py
import json
import pytest
from core.models import ReconData, Idea
from orchestrator import recon


class FinalLLM:
    def __init__(self, payload):
        self._payload = payload
    async def complete(self, role, messages, tools=None):
        assert role == "final_ideas"
        return {"content": self._payload, "tool_calls": None}


@pytest.mark.asyncio
async def test_final_ideas_parsed_and_capped():
    ideas = [{"title": f"идея{i}", "rationale": "r", "sources": ["http://a"]} for i in range(7)]
    payload = json.dumps({"ideas": ideas})
    data = ReconData(query="q", meanings="m", factcheck_md="fc")
    out = await recon._final_ideas(data, FinalLLM(payload), count=5)
    assert len(out) == 5  # срез до count
    assert isinstance(out[0], Idea)
    assert out[0].title == "идея0"
    assert out[0].sources == ["http://a"]


@pytest.mark.asyncio
async def test_final_ideas_bad_json_degrades():
    data = ReconData(query="q")
    assert await recon._final_ideas(data, FinalLLM("сломано"), count=5) == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_final_ideas.py -v`
Expected: FAIL (AttributeError: no attribute '_final_ideas').

- [ ] **Step 3: Implement**

В `orchestrator/recon.py` добавить промпт-константу:

```python
_FINAL_SYSTEM = (
    "Сформулируй финальные идеи для нового контента с учётом смыслов, гипотез и "
    "результатов проверки фактов. Для каждой идеи дай краткое обоснование и, если "
    "есть, ссылки-пруфы. Верни строго JSON "
    '{"ideas": [{"title": "...", "rationale": "...", "sources": ["..."]}]} без пояснений.'
)
```

и функцию:

```python
async def _final_ideas(data: ReconData, llm, count: int) -> list[Idea]:
    user = (
        f"Запрос: {data.query}\n\nСмыслы:\n{data.meanings}\n\n"
        f"Гипотезы:\n{chr(10).join(data.hypotheses)}\n\n"
        f"Проверка фактов:\n{data.factcheck_md}\n\n"
        f"Дай ровно {count} идей."
    )
    msg = await llm.complete("final_ideas", [
        {"role": "system", "content": _FINAL_SYSTEM},
        {"role": "user", "content": user},
    ])
    raw = msg.get("content") or "{}"
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return []
    items = parsed.get("ideas")
    if not isinstance(items, list):
        return []
    ideas: list[Idea] = []
    for it in items[:count]:
        if not isinstance(it, dict):
            continue
        title = it.get("title")
        if not title:
            continue
        srcs = it.get("sources")
        ideas.append(Idea(
            title=str(title),
            rationale=str(it.get("rationale", "")),
            sources=[str(s) for s in srcs] if isinstance(srcs, list) else [],
        ))
    return ideas
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_final_ideas.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add orchestrator/recon.py tests/test_recon_final_ideas.py
git commit -m "feat(recon): final ideas generation (capped, defensive JSON)"
```

---

### Task 9: recon.py — сборка отчёта

**Files:**
- Modify: `orchestrator/recon.py`
- Test: `tests/test_recon_assemble.py`

**Interfaces:**
- Consumes: `ReconData`, `core.models.FinalReport`, `Idea`.
- Produces: `orchestrator.recon.assemble_recon(data: ReconData) -> FinalReport` — markdown с разделами (видео/смыслы/фактчек/идеи); `summary` — краткая выжимка; `sources` = `video_sources + factcheck_sources` (дедуп, порядок сохранён).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_assemble.py
from core.models import ReconData, Idea, FinalReport
from orchestrator import recon


def test_assemble_recon_builds_report():
    data = ReconData(
        query="тренды",
        video_md="VIDEO ANALYTICS",
        video_sources=["http://y/a", "http://y/b"],
        meanings="смыслы темы",
        factcheck_md="проверено",
        factcheck_sources=["http://y/a", "http://src"],  # http://y/a дублируется
        ideas=[
            Idea(title="Челлендж", rationale="заходит молодёжи", sources=["http://src"]),
            Idea(title="До/после", rationale="наглядно"),
        ],
    )
    report = recon.assemble_recon(data)
    assert isinstance(report, FinalReport)
    # все блоки присутствуют
    assert "VIDEO ANALYTICS" in report.body_md
    assert "смыслы темы" in report.body_md
    assert "проверено" in report.body_md
    assert "Челлендж" in report.body_md and "До/после" in report.body_md
    # источники объединены и дедуплицированы с сохранением порядка
    assert report.sources == ["http://y/a", "http://y/b", "http://src"]
    assert report.summary


def test_assemble_recon_handles_empty_blocks():
    data = ReconData(query="q")
    report = recon.assemble_recon(data)
    assert isinstance(report, FinalReport)
    assert report.body_md  # не пустой, помечает пробелы
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_assemble.py -v`
Expected: FAIL (AttributeError: no attribute 'assemble_recon').

- [ ] **Step 3: Implement**

В `orchestrator/recon.py` добавить:

```python
def _dedup(items: list[str]) -> list[str]:
    seen: list[str] = []
    for it in items:
        if it and it not in seen:
            seen.append(it)
    return seen


def assemble_recon(data: ReconData) -> FinalReport:
    video = data.video_md or "_Видео по теме не найдено._"
    meanings = data.meanings or "_Смыслы не выделены._"
    factcheck = data.factcheck_md or "_Проверка фактов недоступна._"
    if data.ideas:
        ideas_md = "\n".join(
            f"{i}. **{idea.title}** — {idea.rationale}"
            + (f"\n   Источники: {', '.join(idea.sources)}" if idea.sources else "")
            for i, idea in enumerate(data.ideas, 1)
        )
    else:
        ideas_md = "_Идеи не сгенерированы._"
    body_md = (
        f"# Разведка темы: {data.query}\n\n"
        f"## 🎬 Аналитика видео\n{video}\n\n"
        f"## 🧠 Смыслы и паттерны\n{meanings}\n\n"
        f"## ✅ Проверка фактов\n{factcheck}\n\n"
        f"## 💡 Идеи\n{ideas_md}\n"
    )
    if data.ideas:
        summary = f"{len(data.ideas)} идей по теме «{data.query}»: " + "; ".join(
            idea.title for idea in data.ideas
        )
    else:
        summary = (data.meanings or f"Разведка темы «{data.query}»")[:400]
    sources = _dedup(list(data.video_sources) + list(data.factcheck_sources))
    return FinalReport(summary=summary[:400], body_md=body_md, sources=sources)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_assemble.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add orchestrator/recon.py tests/test_recon_assemble.py
git commit -m "feat(recon): assemble multi-part recon report"
```

---

### Task 10: recon.py — оркестрация всей цепи

**Files:**
- Modify: `orchestrator/recon.py`
- Test: `tests/test_recon_chain.py`

**Interfaces:**
- Consumes: все шаги выше; `Deps` (`.settings.idea_count`, `.llm`, `.registry`).
- Produces: `orchestrator.recon.run_recon_chain(query: str, deps) -> FinalReport`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_chain.py
import json
import pytest
from core.models import ToolResult, FinalReport
from orchestrator import recon


class ChainLLM:
    """Ветвится по роли: meanings → текст; ideate → JSON; final_ideas → JSON."""
    async def complete(self, role, messages, tools=None):
        if role == "meanings":
            return {"content": "смыслы", "tool_calls": None}
        if role == "ideate":
            return {"content": json.dumps({"hypotheses": ["h1"], "claims": ["c1"]}), "tool_calls": None}
        if role == "final_ideas":
            return {"content": json.dumps({"ideas": [
                {"title": "идея1", "rationale": "r", "sources": ["http://src"]},
            ]}), "tool_calls": None}
        raise AssertionError(f"unexpected role {role}")


class FakeVideoTool:
    async def run(self, query):
        return ToolResult(source="video", content="VID", citations=["http://y/a"])


class FakePerplexity:
    async def run(self, query):
        return ToolResult(source="perplexity", content="факты", citations=["http://pp"])


class Registry:
    def __init__(self):
        self._tools = {"analyze_videos": FakeVideoTool(), "perplexity_search": FakePerplexity()}
    def get(self, name):
        return self._tools[name]


class Settings:
    idea_count = 5


class Deps:
    def __init__(self):
        self.settings = Settings()
        self.llm = ChainLLM()
        self.registry = Registry()


@pytest.mark.asyncio
async def test_run_recon_chain_full():
    report = await recon.run_recon_chain("тренды и идеи для рилс", Deps())
    assert isinstance(report, FinalReport)
    assert "VID" in report.body_md          # видео
    assert "смыслы" in report.body_md       # meanings
    assert "факты" in report.body_md        # factcheck
    assert "идея1" in report.body_md        # финальные идеи
    # источники из видео + фактчека
    assert "http://y/a" in report.sources
    assert "http://pp" in report.sources


@pytest.mark.asyncio
async def test_run_recon_chain_no_video_degrades():
    class EmptyVideo:
        async def run(self, query):
            return ToolResult(source="video", content="нет", citations=[])
    deps = Deps()
    deps.registry._tools["analyze_videos"] = EmptyVideo()
    report = await recon.run_recon_chain("идеи", deps)
    assert isinstance(report, FinalReport)
    assert report.body_md  # не падает, отчёт собран
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_chain.py -v`
Expected: FAIL (AttributeError: no attribute 'run_recon_chain').

- [ ] **Step 3: Implement**

В `orchestrator/recon.py` добавить:

```python
async def run_recon_chain(query: str, deps) -> FinalReport:
    data = ReconData(query=query)
    data.video_md, data.video_sources = await _collect_videos(query, deps)
    data.meanings = await _study_meanings(data, deps.llm)
    data.hypotheses, data.claims = await _generate_hypotheses(data, deps.llm)
    data.factcheck_md, data.factcheck_sources = await _factcheck(data.claims, deps)
    data.ideas = await _final_ideas(data, deps.llm, deps.settings.idea_count)
    return assemble_recon(data)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_chain.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/recon.py tests/test_recon_chain.py
git commit -m "feat(recon): run_recon_chain orchestrates all steps"
```

---

### Task 11: Проводка — роутинг L3 в pipeline + прогресс в handlers

**Files:**
- Modify: `bot/pipeline.py`
- Modify: `bot/handlers.py`
- Test: `tests/test_recon_routing.py`

**Interfaces:**
- Consumes: `run_recon_chain` (Task 10); `classify` → L3 (Task 4); `ResearchRequest.level` L3 (Task 2); `Settings.recon_request_timeout` (Task 1).
- Produces: `handle_query` при `req.level == "L3"` вызывает `run_recon_chain` с таймаутом `recon_request_timeout`; иначе прежняя ветка. Handlers шлёт L3-прогресс.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_recon_routing.py
import pytest
from config.settings import Settings
from core.models import ResearchRequest, FinalReport
from bot.pipeline import Deps, handle_query
import bot.pipeline as pipeline


class FakeRepo:
    async def get_cached(self, query, ttl, now=None):
        return None
    async def save(self, req, report, now=None):
        return None


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    recon_request_timeout=5)


@pytest.mark.asyncio
async def test_l3_routes_to_recon_chain(monkeypatch):
    called = {}
    async def fake_recon(query, deps):
        called["recon"] = query
        return FinalReport(summary="s", body_md="b", sources=[])
    async def fake_orch(*a, **k):
        called["orch"] = True
        return []
    monkeypatch.setattr(pipeline, "run_recon_chain", fake_recon)
    monkeypatch.setattr(pipeline, "run_orchestration", fake_orch)
    deps = Deps(settings=_s(), llm=object(), registry=object(), repo=FakeRepo())
    req = ResearchRequest(user_id=1, chat_id=1, query="идеи для рилс", level="L3")
    report = await handle_query(req, deps)
    assert called.get("recon") == "идеи для рилс"
    assert "orch" not in called  # свободный оркестратор НЕ вызван
    assert isinstance(report, FinalReport)


@pytest.mark.asyncio
async def test_l1_still_routes_to_orchestration(monkeypatch):
    called = {}
    async def fake_recon(query, deps):
        called["recon"] = True
        return FinalReport(summary="s", body_md="b", sources=[])
    async def fake_orch(*a, **k):
        called["orch"] = True
        return []
    async def fake_assemble(query, results, llm):
        return FinalReport(summary="s", body_md="b", sources=[])
    monkeypatch.setattr(pipeline, "run_recon_chain", fake_recon)
    monkeypatch.setattr(pipeline, "run_orchestration", fake_orch)
    monkeypatch.setattr(pipeline, "assemble", fake_assemble)
    deps = Deps(settings=_s(), llm=object(), registry=object(), repo=FakeRepo())
    req = ResearchRequest(user_id=1, chat_id=1, query="факт", level="L1")
    await handle_query(req, deps)
    assert called.get("orch") is True
    assert "recon" not in called
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_routing.py -v`
Expected: FAIL (AttributeError: module 'bot.pipeline' has no attribute 'run_recon_chain').

- [ ] **Step 3: Wire routing in pipeline.py**

В `bot/pipeline.py` добавить импорт (рядом с `from orchestrator.loop import run_orchestration`):

```python
from orchestrator.recon import run_recon_chain
```

и заменить тело `handle_query` (после кэш-проверки) так, чтобы L3 шёл в цепь:

```python
async def handle_query(req: ResearchRequest, deps: Deps) -> FinalReport:
    cached = await deps.repo.get_cached(req.query, deps.settings.cache_ttl)
    if cached is not None:
        return cached

    if req.level == "L3":
        async def _recon() -> FinalReport:
            report = await run_recon_chain(req.query, deps)
            await deps.repo.save(req, report)
            return report
        return await asyncio.wait_for(_recon(), timeout=deps.settings.recon_request_timeout)

    async def _work() -> FinalReport:
        results = await run_orchestration(
            req.query, req.level, deps.llm, deps.registry, deps.settings
        )
        report = await assemble(req.query, results, deps.llm)
        await deps.repo.save(req, report)
        return report

    timeout = (
        deps.settings.video_request_timeout
        if looks_like_video_intent(req.query)
        else deps.settings.request_timeout
    )
    return await asyncio.wait_for(_work(), timeout=timeout)
```

- [ ] **Step 4: Add L3 progress message in handlers.py**

В `bot/handlers.py`, в `on_query`, заменить блок видео-прогресса так, чтобы L3 имел свой текст. Текущий код:

```python
    await message.bot.send_chat_action(message.chat.id, "typing")
    if looks_like_video_intent(message.text):
        await message.answer("Собираю и разбираю видео — это займёт пару минут…")
    level = classify(message.text, deps.settings)
```

Заменить на (сначала классифицируем, затем выбираем сообщение по уровню):

```python
    await message.bot.send_chat_action(message.chat.id, "typing")
    level = classify(message.text, deps.settings)
    if level == "L3":
        await message.answer(
            "Запускаю полную разведку: видео → смыслы → идеи → проверка фактов. "
            "Это займёт несколько минут…"
        )
    elif looks_like_video_intent(message.text):
        await message.answer("Собираю и разбираю видео — это займёт пару минут…")
```

(строку `level = classify(...)` ниже удалить, т.к. теперь классификация выше; `req = ResearchRequest(... level=level ...)` остаётся.)

- [ ] **Step 5: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_recon_routing.py -v`
Expected: PASS

- [ ] **Step 6: Full suite + import smoke**

Run: `./.venv/Scripts/python.exe -m pytest -q -W error::DeprecationWarning`
Expected: all pass, output pristine.

Run: `./.venv/Scripts/python.exe -c "import bot.main, bot.handlers, bot.pipeline, orchestrator.recon; print('wiring OK')"`
Expected: `wiring OK`

- [ ] **Step 7: Commit**

```bash
git add bot/pipeline.py bot/handlers.py tests/test_recon_routing.py
git commit -m "feat(recon): route L3 to recon chain + L3 progress message"
```

---

## Deploy-блокеры (наследуются от связки 3 — починить ДО боевого запуска)

Своих новых рантайм-блокеров у связки 4 нет: Perplexity и OpenRouter уже боевые. Цепь использует `analyze_videos`, поэтому действуют его блокеры: реальные Apify actor_id+схемы, ffmpeg в PATH, первый скач faster-whisper, реальный vision-id, лимит sync-Apify ~300s, cap на размер `download_media`. (См. ledger связки 3.)

## Follow-up (не блокирует)

- Тексты системных промптов ролей meanings/ideate/final_ideas — потюнить на живых ответах.
- Возможный отдельный кэш-TTL для L3 (сейчас общий `cache_ttl`).
- `_factcheck` склеивает все claims в один запрос Perplexity; при большом числе утверждений можно разбивать.
