# Агент-разведчик — MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Собрать Telegram-бота «Агент-разведчик» MVP: запрос → оценка сложности (L1/L2) → Perplexity и/или Firecrawl → синтез отчёта с источниками → доставка в чат.

**Architecture:** Async-приложение на aiogram. Оркестратор крутит свой tool-calling loop через OpenRouter (OpenAI-совместимый API), вызывая изолированные HTTP-инструменты (`tools/perplexity.py`, `tools/firecrawl.py`). Сборщик синтезирует отчёт сильной моделью. SQLite хранит историю и кэш с TTL. Stateless: каждый запрос независим.

**Tech Stack:** Python 3.11+, aiogram 3.x, openai SDK (base_url → OpenRouter), httpx (async HTTP), pydantic v2, PyYAML, python-dotenv, aiosqlite. Тесты: pytest, pytest-asyncio, respx.

## Global Constraints

- Python **3.11+**; весь I/O — async (`async def`, `await`).
- LLM — только через OpenRouter (`OPENROUTER_BASE_URL`, OpenAI-совместимый SDK). Никаких прямых вызовов OpenAI.
- HTTP к внешним сервисам — через `httpx.AsyncClient`; в тестах мокается `respx`.
- Контракты между модулями — pydantic v2 модели из `core/models.py`. Имена и типы менять нельзя.
- TDD: сначала падающий тест, затем минимальная реализация. Частые коммиты.
- Секреты только в `.env` (в git не коммитятся). Поведение — в `config/config.yaml`.
- Связки 3–4 (Apify, Whisper, видео) — вне охвата.

**Prerequisite (git):** план использует частые коммиты. Если репозиторий ещё не инициализирован — выполнить `git init` и добавить `.gitignore` (см. Task 1). Если пользователь предпочитает без git — шаги «Commit» пропускаются.

## File Structure

```
core/models.py            pydantic-контракты: ToolResult, ResearchRequest, FinalReport
config/settings.py        загрузка .env + config.yaml в dataclass Settings
config/config.yaml        модели, лимиты, TTL, пороги эскалации
storage/repository.py     SQLite: requests (история) + cache (TTL), нормализация запроса
llm/client.py             OpenRouter-клиент (OpenAI-совместимый), выбор модели по роли
tools/base.py             протокол Tool, общий результат ToolResult
tools/perplexity.py       связка 1 — HTTP к Perplexity
tools/firecrawl.py        связка 2 — HTTP к Firecrawl
tools/registry.py         реестр инструментов name → instance + tool-schema для LLM
orchestrator/classifier.py  оценка сложности L1/L2
orchestrator/loop.py      async tool-calling loop
assembler/assembler.py    синтез FinalReport сильной моделью
bot/delivery.py           форматирование: резюме в чат + .md вложением
bot/middleware.py         rate-limit на пользователя + семафор конкуренции
bot/handlers.py           /start, обработчик текстовых сообщений
bot/main.py               сборка Dispatcher, запуск long-polling
tests/...                 по модулю на каждый компонент
requirements.txt          зависимости
.env.example              шаблон секретов
```

---

### Task 1: Каркас проекта, зависимости, конфиг

**Files:**
- Create: `requirements.txt`, `.env.example`, `.gitignore`, `config/config.yaml`, `config/__init__.py`, `config/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces: `config.settings.Settings` (dataclass) и `load_settings(config_path: str = "config/config.yaml", env_path: str = ".env") -> Settings`. Поля: `openrouter_api_key, openrouter_base_url, perplexity_api_key, firecrawl_api_key, telegram_bot_token, model_orchestrator: str, model_assembler: str, max_tools_per_request: int, cache_ttl: int, rate_limit_per_min: int, max_concurrency: int, request_timeout: int, tool_timeout: int, tool_retries: int`.

- [ ] **Step 1: Зависимости и шаблоны**

`requirements.txt`:
```
aiogram>=3.4
openai>=1.30
httpx>=0.27
pydantic>=2.6
PyYAML>=6.0
python-dotenv>=1.0
aiosqlite>=0.20
pytest>=8.0
pytest-asyncio>=0.23
respx>=0.21
```

`.env.example`:
```
OPENROUTER_API_KEY=
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
PERPLEXITY_API_KEY=
FIRECRAWL_API_KEY=
TELEGRAM_BOT_TOKEN=
```

`.gitignore`:
```
.env
__pycache__/
*.pyc
*.sqlite3
.pytest_cache/
```

`config/config.yaml`:
```yaml
model_orchestrator: "openai/gpt-4o-mini"
model_assembler: "openai/gpt-4o"
max_tools_per_request: 4
cache_ttl: 10800          # 3 часа, секунды
rate_limit_per_min: 5
max_concurrency: 4
request_timeout: 120      # общий таймаут запроса, секунды
tool_timeout: 30          # таймаут одного инструмента, секунды
tool_retries: 2
# Пороги эскалации — подсказки для LLM (числа, не жёсткие правила)
thresholds:
  long_query_chars: 180
  multi_question_marks: 2
```

`config/__init__.py`: пустой файл.

- [ ] **Step 2: Падающий тест загрузки конфига**

`tests/test_settings.py`:
```python
import os
from config.settings import load_settings

def test_load_settings_reads_env_and_yaml(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("PERPLEXITY_API_KEY", "px-key")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg-token")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: m1\nmodel_assembler: m2\n"
        "max_tools_per_request: 4\ncache_ttl: 100\n"
        "rate_limit_per_min: 5\nmax_concurrency: 4\n"
        "request_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n",
        encoding="utf-8",
    )
    s = load_settings(config_path=str(cfg), env_path=str(tmp_path / "missing.env"))
    assert s.openrouter_api_key == "or-key"
    assert s.model_assembler == "m2"
    assert s.cache_ttl == 100
    assert s.openrouter_base_url == "https://openrouter.ai/api/v1"  # дефолт
```

- [ ] **Step 3: Запустить тест — должен упасть**

Run: `pytest tests/test_settings.py -v`
Expected: FAIL (`ModuleNotFoundError: config.settings`).

- [ ] **Step 4: Реализация `config/settings.py`**

```python
import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    openrouter_api_key: str
    openrouter_base_url: str
    perplexity_api_key: str
    firecrawl_api_key: str
    telegram_bot_token: str
    model_orchestrator: str
    model_assembler: str
    max_tools_per_request: int
    cache_ttl: int
    rate_limit_per_min: int
    max_concurrency: int
    request_timeout: int
    tool_timeout: int
    tool_retries: int


def load_settings(config_path: str = "config/config.yaml", env_path: str = ".env") -> Settings:
    load_dotenv(env_path)
    cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    return Settings(
        openrouter_api_key=os.environ["OPENROUTER_API_KEY"],
        openrouter_base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        perplexity_api_key=os.environ["PERPLEXITY_API_KEY"],
        firecrawl_api_key=os.environ["FIRECRAWL_API_KEY"],
        telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        model_orchestrator=cfg["model_orchestrator"],
        model_assembler=cfg["model_assembler"],
        max_tools_per_request=int(cfg["max_tools_per_request"]),
        cache_ttl=int(cfg["cache_ttl"]),
        rate_limit_per_min=int(cfg["rate_limit_per_min"]),
        max_concurrency=int(cfg["max_concurrency"]),
        request_timeout=int(cfg["request_timeout"]),
        tool_timeout=int(cfg["tool_timeout"]),
        tool_retries=int(cfg["tool_retries"]),
    )
```

- [ ] **Step 5: Запустить тест — PASS**

Run: `pytest tests/test_settings.py -v` → PASS.

- [ ] **Step 6: Commit**

```bash
git add requirements.txt .env.example .gitignore config tests/test_settings.py
git commit -m "feat: project scaffolding and config loader"
```

---

### Task 2: Контракты данных (core/models.py)

**Files:**
- Create: `core/__init__.py`, `core/models.py`
- Test: `tests/test_models.py`

**Interfaces:**
- Produces:
  - `ToolResult(source: str, content: str, citations: list[str] = [], meta: dict = {})`
  - `ResearchRequest(user_id: int, chat_id: int, query: str, level: Literal["L1","L2"])`
  - `FinalReport(summary: str, body_md: str, sources: list[str] = [])`

- [ ] **Step 1: Падающий тест**

`tests/test_models.py`:
```python
from core.models import ToolResult, ResearchRequest, FinalReport

def test_toolresult_defaults():
    r = ToolResult(source="perplexity", content="text")
    assert r.citations == [] and r.meta == {}

def test_research_request_level_validation():
    req = ResearchRequest(user_id=1, chat_id=2, query="q", level="L1")
    assert req.level == "L1"

def test_finalreport_roundtrip():
    rep = FinalReport(summary="s", body_md="# b", sources=["http://x"])
    assert FinalReport.model_validate_json(rep.model_dump_json()) == rep
```

- [ ] **Step 2: Запустить — FAIL** (`ModuleNotFoundError: core.models`).

Run: `pytest tests/test_models.py -v`

- [ ] **Step 3: Реализация `core/models.py`**

```python
from typing import Literal

from pydantic import BaseModel, Field


class ToolResult(BaseModel):
    source: str
    content: str
    citations: list[str] = Field(default_factory=list)
    meta: dict = Field(default_factory=dict)


class ResearchRequest(BaseModel):
    user_id: int
    chat_id: int
    query: str
    level: Literal["L1", "L2"]


class FinalReport(BaseModel):
    summary: str
    body_md: str
    sources: list[str] = Field(default_factory=list)
```

`core/__init__.py`: пустой.

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_models.py -v`

- [ ] **Step 5: Commit**

```bash
git add core tests/test_models.py
git commit -m "feat: pydantic data contracts"
```

---

### Task 3: Хранилище (SQLite: история + кэш с TTL)

**Files:**
- Create: `storage/__init__.py`, `storage/repository.py`
- Test: `tests/test_repository.py`

**Interfaces:**
- Consumes: `core.models.FinalReport`, `ResearchRequest`.
- Produces:
  - `normalize_query(q: str) -> str`, `query_hash(q: str) -> str`
  - `class Repository(db_path: str)` с async-методами:
    - `await init() -> None`
    - `await get_cached(query: str, ttl: int, now: float | None = None) -> FinalReport | None`
    - `await save(req: ResearchRequest, report: FinalReport, now: float | None = None) -> None`

- [ ] **Step 1: Падающий тест**

`tests/test_repository.py`:
```python
import pytest
from core.models import ResearchRequest, FinalReport
from storage.repository import Repository, normalize_query, query_hash

pytestmark = pytest.mark.asyncio

def test_normalize_and_hash_are_stable():
    assert normalize_query("  Hello   World ") == "hello world"
    assert query_hash("Hello World") == query_hash(" hello   world ")

async def test_save_then_get_cached_within_ttl(tmp_path):
    repo = Repository(str(tmp_path / "t.sqlite3"))
    await repo.init()
    req = ResearchRequest(user_id=1, chat_id=1, query="What is X?", level="L1")
    rep = FinalReport(summary="s", body_md="# b", sources=["u"])
    await repo.save(req, rep, now=1000.0)
    got = await repo.get_cached("what is x?", ttl=100, now=1050.0)
    assert got == rep

async def test_cache_expires_after_ttl(tmp_path):
    repo = Repository(str(tmp_path / "t.sqlite3"))
    await repo.init()
    req = ResearchRequest(user_id=1, chat_id=1, query="q", level="L1")
    await repo.save(req, FinalReport(summary="s", body_md="b"), now=1000.0)
    assert await repo.get_cached("q", ttl=100, now=2000.0) is None
```

Добавить в `tests/` файл `conftest.py` с настройкой asyncio (Step 1b).

- [ ] **Step 1b: `tests/conftest.py`**

```python
import pytest

@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"
```

И в корне `pytest.ini`:
```ini
[pytest]
asyncio_mode = auto
```

- [ ] **Step 2: Запустить — FAIL** (`ModuleNotFoundError: storage.repository`).

Run: `pytest tests/test_repository.py -v`

- [ ] **Step 3: Реализация `storage/repository.py`**

```python
import hashlib
import time

import aiosqlite

from core.models import FinalReport, ResearchRequest

_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, chat_id INTEGER, query TEXT, level TEXT,
    report TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS cache (
    query_hash TEXT PRIMARY KEY, report TEXT, created_at REAL
);
"""


def normalize_query(q: str) -> str:
    return " ".join(q.lower().split())


def query_hash(q: str) -> str:
    return hashlib.sha256(normalize_query(q).encode("utf-8")).hexdigest()


class Repository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(_SCHEMA)
            await db.commit()

    async def get_cached(self, query: str, ttl: int, now: float | None = None) -> FinalReport | None:
        now = time.time() if now is None else now
        h = query_hash(query)
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT report, created_at FROM cache WHERE query_hash = ?", (h,)
            ) as cur:
                row = await cur.fetchone()
        if row is None:
            return None
        report_json, created_at = row
        if now - created_at > ttl:
            return None
        return FinalReport.model_validate_json(report_json)

    async def save(self, req: ResearchRequest, report: FinalReport, now: float | None = None) -> None:
        now = time.time() if now is None else now
        report_json = report.model_dump_json()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO requests (user_id, chat_id, query, level, report, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (req.user_id, req.chat_id, req.query, req.level, report_json, now),
            )
            await db.execute(
                "INSERT OR REPLACE INTO cache (query_hash, report, created_at) VALUES (?, ?, ?)",
                (query_hash(req.query), report_json, now),
            )
            await db.commit()
```

`storage/__init__.py`: пустой.

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_repository.py -v`

- [ ] **Step 5: Commit**

```bash
git add storage tests/test_repository.py tests/conftest.py pytest.ini
git commit -m "feat: SQLite repository with TTL cache"
```

---

### Task 4: LLM-клиент (OpenRouter, выбор модели по роли)

**Files:**
- Create: `llm/__init__.py`, `llm/client.py`
- Test: `tests/test_llm_client.py`

**Interfaces:**
- Consumes: `config.settings.Settings`.
- Produces: `class LLMClient(settings: Settings)` с методом
  `await complete(role: Literal["orchestrator","assembler"], messages: list[dict], tools: list[dict] | None = None) -> dict`.
  Возвращает «сырое» сообщение ассистента в OpenAI-формате: `{"content": str | None, "tool_calls": list | None}`. Модель выбирается по `role`: `orchestrator → settings.model_orchestrator`, `assembler → settings.model_assembler`.

- [ ] **Step 1: Падающий тест (мок openai через monkeypatch)**

`tests/test_llm_client.py`:
```python
import pytest
from config.settings import Settings
from llm.client import LLMClient

def _settings():
    return Settings(
        openrouter_api_key="k", openrouter_base_url="http://x/v1",
        perplexity_api_key="p", firecrawl_api_key="f", telegram_bot_token="t",
        model_orchestrator="m-orch", model_assembler="m-asm",
        max_tools_per_request=4, cache_ttl=100, rate_limit_per_min=5,
        max_concurrency=4, request_timeout=120, tool_timeout=30, tool_retries=2,
    )

@pytest.mark.asyncio
async def test_complete_uses_role_model(monkeypatch):
    captured = {}

    class FakeMessage:
        content = "hi"
        tool_calls = None

    class FakeResp:
        choices = [type("C", (), {"message": FakeMessage()})()]

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return FakeResp()

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    client = LLMClient(_settings())
    monkeypatch.setattr(client, "_client", FakeClient())

    msg = await client.complete("assembler", [{"role": "user", "content": "q"}])
    assert captured["model"] == "m-asm"
    assert msg["content"] == "hi"
```

- [ ] **Step 2: Запустить — FAIL** (`ModuleNotFoundError: llm.client`).

Run: `pytest tests/test_llm_client.py -v`

- [ ] **Step 3: Реализация `llm/client.py`**

```python
from typing import Literal

from openai import AsyncOpenAI

from config.settings import Settings

Role = Literal["orchestrator", "assembler"]


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
        )

    def _model_for(self, role: Role) -> str:
        if role == "orchestrator":
            return self._settings.model_orchestrator
        return self._settings.model_assembler

    async def complete(
        self,
        role: Role,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> dict:
        kwargs: dict = {"model": self._model_for(role), "messages": messages}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        resp = await self._client.chat.completions.create(**kwargs)
        message = resp.choices[0].message
        tool_calls = None
        if getattr(message, "tool_calls", None):
            tool_calls = [
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                }
                for tc in message.tool_calls
            ]
        return {"content": message.content, "tool_calls": tool_calls}
```

`llm/__init__.py`: пустой.

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_llm_client.py -v`

- [ ] **Step 5: Commit**

```bash
git add llm tests/test_llm_client.py
git commit -m "feat: OpenRouter LLM client with per-role model"
```

---

### Task 5: База инструментов и реестр

**Files:**
- Create: `tools/__init__.py`, `tools/base.py`, `tools/registry.py`
- Test: `tests/test_registry.py`

**Interfaces:**
- Consumes: `core.models.ToolResult`.
- Produces:
  - `class Tool(Protocol)`: атрибуты `name: str`, `description: str`, `parameters: dict` (JSON-schema аргументов); метод `await run(**kwargs) -> ToolResult`.
  - `class ToolRegistry(tools: list[Tool])` с `get(name) -> Tool`, `schemas() -> list[dict]` (OpenAI tools-формат), `names() -> list[str]`.

- [ ] **Step 1: Падающий тест**

`tests/test_registry.py`:
```python
import pytest
from core.models import ToolResult
from tools.registry import ToolRegistry

class FakeTool:
    name = "echo"
    description = "Echo back"
    parameters = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}
    async def run(self, **kwargs):
        return ToolResult(source="echo", content=kwargs["q"])

def test_schemas_in_openai_format():
    reg = ToolRegistry([FakeTool()])
    schema = reg.schemas()[0]
    assert schema["type"] == "function"
    assert schema["function"]["name"] == "echo"
    assert schema["function"]["parameters"]["required"] == ["q"]

@pytest.mark.asyncio
async def test_get_and_run():
    reg = ToolRegistry([FakeTool()])
    res = await reg.get("echo").run(q="hello")
    assert res.content == "hello"
```

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_registry.py -v`

- [ ] **Step 3: Реализация**

`tools/base.py`:
```python
from typing import Protocol, runtime_checkable

from core.models import ToolResult


@runtime_checkable
class Tool(Protocol):
    name: str
    description: str
    parameters: dict

    async def run(self, **kwargs) -> ToolResult: ...
```

`tools/registry.py`:
```python
from tools.base import Tool


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._by_name = {t.name: t for t in tools}

    def get(self, name: str) -> Tool:
        return self._by_name[name]

    def names(self) -> list[str]:
        return list(self._by_name)

    def schemas(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._by_name.values()
        ]
```

`tools/__init__.py`: пустой.

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_registry.py -v`

- [ ] **Step 5: Commit**

```bash
git add tools/__init__.py tools/base.py tools/registry.py tests/test_registry.py
git commit -m "feat: tool protocol and registry"
```

---

### Task 6: Инструмент Perplexity (связка 1)

**Files:**
- Create: `tools/perplexity.py`
- Test: `tests/test_perplexity.py`

**Interfaces:**
- Consumes: `config.settings.Settings`, `core.models.ToolResult`.
- Produces: `class PerplexityTool(settings: Settings)` реализующий `Tool`: `name="perplexity_search"`, `parameters` с полем `query: str`; `await run(query: str) -> ToolResult` (HTTP POST к Perplexity, возвращает `content` = ответ, `citations` = ссылки).

- [ ] **Step 1: Падающий тест (respx-мок)**

`tests/test_perplexity.py`:
```python
import httpx, pytest, respx
from config.settings import Settings
from tools.perplexity import PerplexityTool

def _s():
    return Settings("k","http://x/v1","px","fc","tg","mo","ma",4,100,5,4,120,30,2)

@pytest.mark.asyncio
@respx.mock
async def test_perplexity_returns_content_and_citations():
    respx.post("https://api.perplexity.ai/chat/completions").mock(
        return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "Answer text"}}],
            "citations": ["http://a", "http://b"],
        })
    )
    tool = PerplexityTool(_s())
    res = await tool.run(query="what is x")
    assert res.source == "perplexity"
    assert res.content == "Answer text"
    assert res.citations == ["http://a", "http://b"]
```

Примечание: `Settings(...)` создаётся позиционно в порядке полей dataclass из Task 1.

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_perplexity.py -v`

- [ ] **Step 3: Реализация `tools/perplexity.py`**

```python
import httpx

from config.settings import Settings
from core.models import ToolResult

_ENDPOINT = "https://api.perplexity.ai/chat/completions"


class PerplexityTool:
    name = "perplexity_search"
    description = "Поиск свежих фактов с подтверждающими ссылками. Для фактических вопросов."
    parameters = {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Поисковый запрос"}},
        "required": ["query"],
    }

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def run(self, query: str) -> ToolResult:
        headers = {"Authorization": f"Bearer {self._settings.perplexity_api_key}"}
        payload = {
            "model": "sonar",
            "messages": [{"role": "user", "content": query}],
        }
        async with httpx.AsyncClient(timeout=self._settings.tool_timeout) as client:
            resp = await client.post(_ENDPOINT, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        citations = data.get("citations", [])
        return ToolResult(source="perplexity", content=content, citations=citations)
```

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_perplexity.py -v`

- [ ] **Step 5: Commit**

```bash
git add tools/perplexity.py tests/test_perplexity.py
git commit -m "feat: Perplexity tool (connector 1)"
```

---

### Task 7: Инструмент Firecrawl (связка 2)

**Files:**
- Create: `tools/firecrawl.py`
- Test: `tests/test_firecrawl.py`

**Interfaces:**
- Consumes: `config.settings.Settings`, `core.models.ToolResult`.
- Produces: `class FirecrawlTool(settings: Settings)` реализующий `Tool`: `name="firecrawl_scrape"`, `parameters` с полем `url: str`; `await run(url: str) -> ToolResult` (HTTP POST к Firecrawl `/v1/scrape`, `content` = markdown, `meta["url"]`).

- [ ] **Step 1: Падающий тест (respx-мок)**

`tests/test_firecrawl.py`:
```python
import httpx, pytest, respx
from config.settings import Settings
from tools.firecrawl import FirecrawlTool

def _s():
    return Settings("k","http://x/v1","px","fc","tg","mo","ma",4,100,5,4,120,30,2)

@pytest.mark.asyncio
@respx.mock
async def test_firecrawl_returns_markdown():
    respx.post("https://api.firecrawl.dev/v1/scrape").mock(
        return_value=httpx.Response(200, json={"data": {"markdown": "# Page", "metadata": {"sourceURL": "http://p"}}})
    )
    tool = FirecrawlTool(_s())
    res = await tool.run(url="http://p")
    assert res.source == "firecrawl"
    assert res.content == "# Page"
    assert res.meta["url"] == "http://p"
```

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_firecrawl.py -v`

- [ ] **Step 3: Реализация `tools/firecrawl.py`**

```python
import httpx

from config.settings import Settings
from core.models import ToolResult

_ENDPOINT = "https://api.firecrawl.dev/v1/scrape"


class FirecrawlTool:
    name = "firecrawl_scrape"
    description = "Спарсить веб-страницу/статью/PDF в markdown. Для первоисточников и документов."
    parameters = {
        "type": "object",
        "properties": {"url": {"type": "string", "description": "URL для парсинга"}},
        "required": ["url"],
    }

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def run(self, url: str) -> ToolResult:
        headers = {"Authorization": f"Bearer {self._settings.firecrawl_api_key}"}
        payload = {"url": url, "formats": ["markdown"]}
        async with httpx.AsyncClient(timeout=self._settings.tool_timeout) as client:
            resp = await client.post(_ENDPOINT, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        body = data.get("data", {})
        markdown = body.get("markdown", "")
        source_url = body.get("metadata", {}).get("sourceURL", url)
        return ToolResult(source="firecrawl", content=markdown, meta={"url": source_url})
```

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_firecrawl.py -v`

- [ ] **Step 5: Commit**

```bash
git add tools/firecrawl.py tests/test_firecrawl.py
git commit -m "feat: Firecrawl tool (connector 2)"
```

---

### Task 8: Классификатор сложности (L1/L2)

**Files:**
- Create: `orchestrator/__init__.py`, `orchestrator/classifier.py`
- Test: `tests/test_classifier.py`

**Interfaces:**
- Consumes: `config.settings.Settings`.
- Produces: `classify(query: str, settings: Settings) -> Literal["L1","L2"]` — эвристика по подсказкам-порогам: длинный запрос (≥ `thresholds.long_query_chars`) или ≥ `multi_question_marks` вопросительных знаков, или несколько подвопросов → `L2`; иначе `L1`. (Пороги читаются из yaml; в MVP — детерминированная эвристика, не вызов LLM, чтобы экономить.)

Примечание: пороги `thresholds` нужно добавить в `Settings`. Расширить dataclass и `load_settings` полями `long_query_chars: int`, `multi_question_marks: int` (читать из `cfg["thresholds"]`). Обновить `tests/test_settings.py`: добавить блок `thresholds` в yaml и проверить чтение.

- [ ] **Step 1: Расширить Settings**

В `config/settings.py` добавить в dataclass поля и в `load_settings`:
```python
    long_query_chars: int
    multi_question_marks: int
```
```python
        long_query_chars=int(cfg["thresholds"]["long_query_chars"]),
        multi_question_marks=int(cfg["thresholds"]["multi_question_marks"]),
```
В `tests/test_settings.py` в yaml добавить:
```python
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n"
```
и ассерт `assert s.long_query_chars == 180`.

- [ ] **Step 2: Падающий тест классификатора**

`tests/test_classifier.py`:
```python
from config.settings import Settings
from orchestrator.classifier import classify

def _s():
    return Settings("k","u","p","f","t","mo","ma",4,100,5,4,120,30,2,180,2)

def test_short_factual_is_l1():
    assert classify("Кто президент Франции?", _s()) == "L1"

def test_long_query_is_l2():
    assert classify("x" * 200, _s()) == "L2"

def test_multiple_questions_is_l2():
    assert classify("Что такое A? А что насчёт B? И C?", _s()) == "L2"
```

- [ ] **Step 3: Запустить — FAIL** (модуль/поля отсутствуют). Run: `pytest tests/test_classifier.py tests/test_settings.py -v`

- [ ] **Step 4: Реализация `orchestrator/classifier.py`**

```python
from typing import Literal

from config.settings import Settings


def classify(query: str, settings: Settings) -> Literal["L1", "L2"]:
    q = query.strip()
    if len(q) >= settings.long_query_chars:
        return "L2"
    if q.count("?") >= settings.multi_question_marks:
        return "L2"
    return "L1"
```

`orchestrator/__init__.py`: пустой.

- [ ] **Step 5: Запустить — PASS.** Run: `pytest tests/test_classifier.py tests/test_settings.py -v`

- [ ] **Step 6: Commit**

```bash
git add orchestrator/__init__.py orchestrator/classifier.py config/settings.py tests/test_classifier.py tests/test_settings.py
git commit -m "feat: complexity classifier L1/L2"
```

---

### Task 9: Tool-calling loop оркестратора

**Files:**
- Create: `orchestrator/loop.py`
- Test: `tests/test_loop.py`

**Interfaces:**
- Consumes: `LLMClient.complete`, `ToolRegistry`, `Settings`, `core.models.ToolResult`.
- Produces: `await run_orchestration(query: str, level: str, llm: LLMClient, registry: ToolRegistry, settings: Settings) -> list[ToolResult]`. Логика: системный промпт + запрос → LLM (role="orchestrator", tools=registry.schemas()) → пока модель возвращает `tool_calls` и не превышен `max_tools_per_request`: исполнить инструменты (с ретраями/таймаутом, ошибка инструмента → пропуск, не падаем), добавить результаты в messages, снова спросить LLM. Вернуть накопленные `ToolResult`.

- [ ] **Step 1: Падающий тест с фейковым LLM и реестром**

`tests/test_loop.py`:
```python
import pytest
from core.models import ToolResult
from tools.registry import ToolRegistry
from orchestrator.loop import run_orchestration
from config.settings import Settings

def _s():
    return Settings("k","u","p","f","t","mo","ma",4,100,5,4,120,30,2,180,2)

class FakeTool:
    name = "perplexity_search"
    description = "d"
    parameters = {"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}
    async def run(self, **kw):
        return ToolResult(source="perplexity", content="RESULT:" + kw["query"])

class ScriptedLLM:
    """Первый ответ — tool_call, второй — финальный текст."""
    def __init__(self):
        self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return {"content": None, "tool_calls": [
                {"id": "1", "name": "perplexity_search", "arguments": '{"query": "x"}'}
            ]}
        return {"content": "done", "tool_calls": None}

@pytest.mark.asyncio
async def test_loop_executes_tool_and_collects_results():
    reg = ToolRegistry([FakeTool()])
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, _s())
    assert len(results) == 1
    assert results[0].content == "RESULT:x"

@pytest.mark.asyncio
async def test_tool_error_is_skipped_not_fatal():
    class BoomTool(FakeTool):
        async def run(self, **kw):
            raise RuntimeError("boom")
    reg = ToolRegistry([BoomTool()])
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, _s())
    assert results == []  # ошибка инструмента → пропуск, без исключения
```

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_loop.py -v`

- [ ] **Step 3: Реализация `orchestrator/loop.py`**

```python
import asyncio
import json
import logging

from config.settings import Settings
from core.models import ToolResult

logger = logging.getLogger(__name__)

_SYSTEM = (
    "Ты — Агент-разведчик. Используй инструменты, идя от простого к сложному. "
    "Простой фактический вопрос → perplexity_search. Нужны первоисточники, статьи, "
    "PDF или несколько подвопросов → добавь firecrawl_scrape. Не вызывай лишних "
    "инструментов. Всегда сохраняй источники."
)


async def _run_tool(tool, args: dict, settings: Settings) -> ToolResult | None:
    for attempt in range(settings.tool_retries + 1):
        try:
            return await asyncio.wait_for(tool.run(**args), timeout=settings.tool_timeout)
        except Exception as exc:  # noqa: BLE001 — деградация: пропускаем инструмент
            logger.warning("tool %s failed (attempt %d): %s", tool.name, attempt + 1, exc)
            if attempt < settings.tool_retries:
                await asyncio.sleep(2 ** attempt)
    return None


async def run_orchestration(query, level, llm, registry, settings: Settings) -> list[ToolResult]:
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": f"[Уровень сложности: {level}] {query}"},
    ]
    results: list[ToolResult] = []
    tool_budget = settings.max_tools_per_request

    while tool_budget > 0:
        msg = await llm.complete("orchestrator", messages, tools=registry.schemas())
        tool_calls = msg.get("tool_calls")
        if not tool_calls:
            break
        messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": tool_calls})
        for call in tool_calls:
            if tool_budget <= 0:
                break
            tool_budget -= 1
            args = json.loads(call["arguments"]) if call["arguments"] else {}
            tool = registry.get(call["name"])
            res = await _run_tool(tool, args, settings)
            if res is not None:
                results.append(res)
                tool_content = res.content
            else:
                tool_content = f"[инструмент {call['name']} недоступен — пропуск]"
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": tool_content})
    return results
```

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_loop.py -v`

- [ ] **Step 5: Commit**

```bash
git add orchestrator/loop.py tests/test_loop.py
git commit -m "feat: orchestrator tool-calling loop with degradation"
```

---

### Task 10: Сборщик отчёта (assembler)

**Files:**
- Create: `assembler/__init__.py`, `assembler/assembler.py`
- Test: `tests/test_assembler.py`

**Interfaces:**
- Consumes: `LLMClient.complete`, `core.models.ToolResult`, `FinalReport`.
- Produces: `await assemble(query: str, results: list[ToolResult], llm: LLMClient) -> FinalReport`. Передаёт собранные данные сильной модели (role="assembler"), просит markdown-отчёт. `summary` = первый абзац / первые ~400 символов `body_md`; `sources` = объединённые `citations` + `meta["url"]` из результатов (уникальные, порядок сохранён). Если `results` пуст → честный отчёт о нехватке данных.

- [ ] **Step 1: Падающий тест**

`tests/test_assembler.py`:
```python
import pytest
from core.models import ToolResult, FinalReport
from assembler.assembler import assemble

class FakeLLM:
    async def complete(self, role, messages, tools=None):
        assert role == "assembler"
        return {"content": "## Итог\nКраткое резюме.\n\nДетали...", "tool_calls": None}

@pytest.mark.asyncio
async def test_assemble_builds_report_with_sources():
    results = [
        ToolResult(source="perplexity", content="c1", citations=["http://a"]),
        ToolResult(source="firecrawl", content="c2", meta={"url": "http://b"}),
    ]
    rep = await assemble("q", results, FakeLLM())
    assert isinstance(rep, FinalReport)
    assert "Краткое резюме" in rep.summary
    assert rep.sources == ["http://a", "http://b"]

@pytest.mark.asyncio
async def test_assemble_empty_results_is_honest():
    rep = await assemble("q", [], FakeLLM())
    assert rep.sources == []
```

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_assembler.py -v`

- [ ] **Step 3: Реализация `assembler/assembler.py`**

```python
from core.models import FinalReport, ToolResult

_SYSTEM = (
    "Собери из предоставленных данных связный, точный ответ. Опирайся только на данные, "
    "не выдумывай. Приведи ссылки/источники к ключевым утверждениям. Формат: краткое "
    "резюме сверху, затем детали. Markdown. Если данных не хватает — честно укажи пробелы."
)


def _collect_sources(results: list[ToolResult]) -> list[str]:
    seen: list[str] = []
    for r in results:
        for c in r.citations:
            if c not in seen:
                seen.append(c)
        url = r.meta.get("url")
        if url and url not in seen:
            seen.append(url)
    return seen


def _summarize(body_md: str) -> str:
    for para in body_md.split("\n\n"):
        text = para.strip().lstrip("#").strip()
        if text:
            return text[:400]
    return body_md[:400]


async def assemble(query: str, results: list[ToolResult], llm) -> FinalReport:
    data_block = "\n\n".join(
        f"[Источник: {r.source}]\n{r.content}" for r in results
    ) or "[Данные не собраны]"
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": f"Запрос: {query}\n\nСобранные данные:\n{data_block}"},
    ]
    msg = await llm.complete("assembler", messages)
    body_md = msg.get("content") or "Недостаточно данных для ответа."
    return FinalReport(
        summary=_summarize(body_md),
        body_md=body_md,
        sources=_collect_sources(results),
    )
```

`assembler/__init__.py`: пустой.

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_assembler.py -v`

- [ ] **Step 5: Commit**

```bash
git add assembler tests/test_assembler.py
git commit -m "feat: report assembler"
```

---

### Task 11: Доставка ответа в Telegram (форматирование + .md)

**Files:**
- Create: `bot/__init__.py`, `bot/delivery.py`
- Test: `tests/test_delivery.py`

**Interfaces:**
- Consumes: `core.models.FinalReport`.
- Produces:
  - `TELEGRAM_LIMIT = 3500` (запас под лимит 4096)
  - `build_delivery(report: FinalReport) -> tuple[str, bytes | None]` — возвращает `(text, file_bytes)`. Если `body_md` помещается в лимит → `(полный markdown, None)`. Иначе `(summary + список источников + «полный отчёт во вложении», body_md.encode())`.

- [ ] **Step 1: Падающий тест**

`tests/test_delivery.py`:
```python
from core.models import FinalReport
from bot.delivery import build_delivery, TELEGRAM_LIMIT

def test_short_report_inline():
    rep = FinalReport(summary="s", body_md="# Короткий отчёт", sources=["http://a"])
    text, file_bytes = build_delivery(rep)
    assert file_bytes is None
    assert "Короткий отчёт" in text

def test_long_report_goes_to_file():
    rep = FinalReport(summary="Резюме", body_md="x" * (TELEGRAM_LIMIT + 10), sources=["http://a"])
    text, file_bytes = build_delivery(rep)
    assert file_bytes is not None
    assert "Резюме" in text
    assert "http://a" in text
    assert len(text) <= TELEGRAM_LIMIT
```

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_delivery.py -v`

- [ ] **Step 3: Реализация `bot/delivery.py`**

```python
from core.models import FinalReport

TELEGRAM_LIMIT = 3500


def build_delivery(report: FinalReport) -> tuple[str, bytes | None]:
    if len(report.body_md) <= TELEGRAM_LIMIT:
        return report.body_md, None
    sources = "\n".join(f"• {s}" for s in report.sources)
    text = (
        f"{report.summary}\n\n"
        f"Источники:\n{sources}\n\n"
        f"📄 Полный отчёт — во вложении."
    )[:TELEGRAM_LIMIT]
    return text, report.body_md.encode("utf-8")
```

`bot/__init__.py`: пустой.

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_delivery.py -v`

- [ ] **Step 5: Commit**

```bash
git add bot/__init__.py bot/delivery.py tests/test_delivery.py
git commit -m "feat: Telegram delivery formatting with .md fallback"
```

---

### Task 12: Middleware — rate-limit + семафор конкуренции

**Files:**
- Create: `bot/middleware.py`
- Test: `tests/test_middleware.py`

**Interfaces:**
- Consumes: ничего из прошлых задач (самодостаточно).
- Produces:
  - `class RateLimiter(per_min: int)` с `allow(user_id: int, now: float | None = None) -> bool` (скользящее окно 60 с).
  - `class ThrottleMiddleware(BaseMiddleware)` (aiogram) с rate-limit + `asyncio.Semaphore(max_concurrency)`: при превышении rate-limit отвечает текстом и НЕ вызывает handler.

- [ ] **Step 1: Падающий тест RateLimiter (без aiogram)**

`tests/test_middleware.py`:
```python
from bot.middleware import RateLimiter

def test_rate_limiter_blocks_after_limit():
    rl = RateLimiter(per_min=2)
    assert rl.allow(1, now=0.0) is True
    assert rl.allow(1, now=1.0) is True
    assert rl.allow(1, now=2.0) is False          # 3-й за минуту
    assert rl.allow(1, now=61.0) is True          # окно сдвинулось

def test_rate_limiter_is_per_user():
    rl = RateLimiter(per_min=1)
    assert rl.allow(1, now=0.0) is True
    assert rl.allow(2, now=0.0) is True
```

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_middleware.py -v`

- [ ] **Step 3: Реализация `bot/middleware.py`**

```python
import asyncio
import time
from collections import defaultdict, deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message


class RateLimiter:
    def __init__(self, per_min: int) -> None:
        self._per_min = per_min
        self._events: dict[int, deque[float]] = defaultdict(deque)

    def allow(self, user_id: int, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        q = self._events[user_id]
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= self._per_min:
            return False
        q.append(now)
        return True


class ThrottleMiddleware(BaseMiddleware):
    def __init__(self, per_min: int, max_concurrency: int) -> None:
        self._rl = RateLimiter(per_min)
        self._sem = asyncio.Semaphore(max_concurrency)

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        user_id = event.from_user.id
        if not self._rl.allow(user_id):
            await event.answer("Слишком много запросов. Подождите минуту 🙏")
            return None
        async with self._sem:
            return await handler(event, data)
```

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_middleware.py -v`

- [ ] **Step 5: Commit**

```bash
git add bot/middleware.py tests/test_middleware.py
git commit -m "feat: rate-limit and concurrency middleware"
```

---

### Task 13: Пайплайн запроса + хэндлеры + entrypoint

**Files:**
- Create: `bot/pipeline.py`, `bot/handlers.py`, `bot/main.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: всё предыдущее (`classify`, `run_orchestration`, `assemble`, `Repository`, `LLMClient`, `ToolRegistry`, `build_delivery`, `Settings`).
- Produces:
  - `await handle_query(req: ResearchRequest, deps: Deps) -> FinalReport` — кэш-чек → классификация (если уровень не задан) → оркестрация → сборка → сохранение → возврат отчёта.
  - `class Deps` (dataclass): `settings, llm, registry, repo`.
  - `bot/handlers.py`: router с `/start` и обработчиком текста (строит `ResearchRequest`, зовёт `handle_query`, шлёт через `build_delivery`).
  - `bot/main.py`: `async def main()` — собирает Settings, Deps, Dispatcher с `ThrottleMiddleware`, `repo.init()`, запускает polling.

- [ ] **Step 1: Падающий тест пайплайна (всё замокано, кэш-путь и полный путь)**

`tests/test_pipeline.py`:
```python
import pytest
from core.models import ResearchRequest, FinalReport, ToolResult
from bot.pipeline import handle_query, Deps
from config.settings import Settings

def _s():
    return Settings("k","u","p","f","t","mo","ma",4,100,5,4,120,30,2,180,2)

class FakeRepo:
    def __init__(self, cached=None):
        self._cached = cached
        self.saved = None
    async def get_cached(self, query, ttl, now=None):
        return self._cached
    async def save(self, req, report, now=None):
        self.saved = (req, report)

class FakeLLM:
    async def complete(self, role, messages, tools=None):
        if role == "orchestrator":
            return {"content": None, "tool_calls": [
                {"id":"1","name":"perplexity_search","arguments":'{"query":"x"}'}]}
        return {"content": "## Итог\nрезюме", "tool_calls": None}

class FakeTool:
    name="perplexity_search"; description="d"
    parameters={"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}
    async def run(self, **kw): return ToolResult(source="perplexity", content="c", citations=["http://a"])

@pytest.mark.asyncio
async def test_cache_hit_short_circuits():
    cached = FinalReport(summary="s", body_md="b")
    from tools.registry import ToolRegistry
    deps = Deps(_s(), FakeLLM(), ToolRegistry([FakeTool()]), FakeRepo(cached=cached))
    req = ResearchRequest(user_id=1, chat_id=1, query="q", level="L1")
    rep = await handle_query(req, deps)
    assert rep is cached

@pytest.mark.asyncio
async def test_full_path_runs_and_saves():
    from tools.registry import ToolRegistry
    repo = FakeRepo(cached=None)
    deps = Deps(_s(), FakeLLM(), ToolRegistry([FakeTool()]), repo)
    req = ResearchRequest(user_id=1, chat_id=1, query="Кто такой X?", level="L1")
    rep = await handle_query(req, deps)
    assert "резюме" in rep.body_md
    assert repo.saved is not None
    assert rep.sources == ["http://a"]
```

- [ ] **Step 2: Запустить — FAIL.** Run: `pytest tests/test_pipeline.py -v`

- [ ] **Step 3: Реализация `bot/pipeline.py`**

```python
from dataclasses import dataclass

from assembler.assembler import assemble
from config.settings import Settings
from core.models import FinalReport, ResearchRequest
from orchestrator.loop import run_orchestration


@dataclass
class Deps:
    settings: Settings
    llm: object
    registry: object
    repo: object


async def handle_query(req: ResearchRequest, deps: Deps) -> FinalReport:
    cached = await deps.repo.get_cached(req.query, deps.settings.cache_ttl)
    if cached is not None:
        return cached
    results = await run_orchestration(
        req.query, req.level, deps.llm, deps.registry, deps.settings
    )
    report = await assemble(req.query, results, deps.llm)
    await deps.repo.save(req, report)
    return report
```

- [ ] **Step 4: Запустить — PASS.** Run: `pytest tests/test_pipeline.py -v`

- [ ] **Step 5: Реализация `bot/handlers.py`** (покрывается ручным/смоук-тестом в Task 14)

```python
from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import BufferedInputFile, Message

from bot.delivery import build_delivery
from bot.pipeline import Deps, handle_query
from core.models import ResearchRequest
from orchestrator.classifier import classify

router = Router()


@router.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(
        "Привет! Я Агент-разведчик. Пришли запрос — соберу проверенный ответ с источниками."
    )


@router.message(F.text)
async def on_query(message: Message, deps: Deps) -> None:
    await message.bot.send_chat_action(message.chat.id, "typing")
    level = classify(message.text, deps.settings)
    req = ResearchRequest(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        query=message.text,
        level=level,
    )
    try:
        report = await handle_query(req, deps)
    except Exception:  # noqa: BLE001
        await message.answer("Не удалось обработать запрос. Попробуйте позже.")
        raise
    text, file_bytes = build_delivery(report)
    if file_bytes is None:
        await message.answer(text)
    else:
        await message.answer(text)
        await message.answer_document(
            BufferedInputFile(file_bytes, filename="report.md")
        )
```

- [ ] **Step 6: Реализация `bot/main.py`**

```python
import asyncio
import logging

from aiogram import Bot, Dispatcher

from bot.handlers import router
from bot.middleware import ThrottleMiddleware
from bot.pipeline import Deps
from config.settings import load_settings
from llm.client import LLMClient
from storage.repository import Repository
from tools.firecrawl import FirecrawlTool
from tools.perplexity import PerplexityTool
from tools.registry import ToolRegistry


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = load_settings()

    repo = Repository("scout.sqlite3")
    await repo.init()
    registry = ToolRegistry([PerplexityTool(settings), FirecrawlTool(settings)])
    deps = Deps(settings=settings, llm=LLMClient(settings), registry=registry, repo=repo)

    bot = Bot(settings.telegram_bot_token)
    dp = Dispatcher()
    dp.message.middleware(ThrottleMiddleware(settings.rate_limit_per_min, settings.max_concurrency))
    dp["deps"] = deps
    dp.include_router(router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 7: Запустить весь набор тестов — PASS.** Run: `pytest -v`

- [ ] **Step 8: Commit**

```bash
git add bot/pipeline.py bot/handlers.py bot/main.py tests/test_pipeline.py
git commit -m "feat: request pipeline, handlers and entrypoint"
```

---

### Task 14: E2E-смоук с замоканными внешними сервисами

**Files:**
- Test: `tests/test_e2e_smoke.py`

**Interfaces:**
- Consumes: всё. Проверяет связку classify → orchestration (LLM мокается через фейк) → tools (respx-мок HTTP) → assemble → delivery, без реального Telegram.

- [ ] **Step 1: Тест сквозного пути**

`tests/test_e2e_smoke.py`:
```python
import httpx, pytest, respx
from config.settings import Settings
from core.models import ResearchRequest
from bot.pipeline import Deps, handle_query
from bot.delivery import build_delivery
from tools.perplexity import PerplexityTool
from tools.registry import ToolRegistry

def _s():
    return Settings("k","http://x/v1","px","fc","tg","mo","ma",4,100,5,4,120,30,2,180,2)

class ScriptedLLM:
    def __init__(self): self.n = 0
    async def complete(self, role, messages, tools=None):
        if role == "orchestrator":
            self.n += 1
            if self.n == 1:
                return {"content": None, "tool_calls":[
                    {"id":"1","name":"perplexity_search","arguments":'{"query":"x"}'}]}
            return {"content": None, "tool_calls": None}
        return {"content": "## Итог\nПроверенный ответ.", "tool_calls": None}

class MemRepo:
    async def get_cached(self, q, ttl, now=None): return None
    async def save(self, req, report, now=None): pass

@pytest.mark.asyncio
@respx.mock
async def test_end_to_end_smoke():
    respx.post("https://api.perplexity.ai/chat/completions").mock(
        return_value=httpx.Response(200, json={
            "choices":[{"message":{"content":"Факт"}}], "citations":["http://a"]})
    )
    deps = Deps(_s(), ScriptedLLM(), ToolRegistry([PerplexityTool(_s())]), MemRepo())
    req = ResearchRequest(user_id=1, chat_id=1, query="Кто такой X?", level="L1")
    report = await handle_query(req, deps)
    assert "Проверенный ответ" in report.body_md
    assert report.sources == ["http://a"]
    text, file_bytes = build_delivery(report)
    assert file_bytes is None
    assert "Проверенный ответ" in text
```

- [ ] **Step 2: Запустить — должен пройти.** Run: `pytest tests/test_e2e_smoke.py -v`

- [ ] **Step 3: Прогнать весь набор.** Run: `pytest -v` → все PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/test_e2e_smoke.py
git commit -m "test: end-to-end smoke with mocked services"
```

---

## Self-Review (выполнено при написании плана)

**Spec coverage:**
- §3 Модули → Tasks 1–13 (по модулю на задачу). ✅
- §4 Поток (кэш-чек, классификация, оркестрация, сборка, доставка, сохранение) → Task 13 (`handle_query`) + Task 14. ✅
- §5 Контракты → Task 2. ✅
- §6 Конфигурация (.env + yaml) → Task 1 + Task 8 (thresholds). ✅
- §7 Ошибки/деградация → Task 9 (`_run_tool` ретраи/пропуск), Task 13 (handler try/except). ✅
- §8 Тестирование (юнит tools, оркестратор L1/L2, сборщик-источники, storage TTL, e2e) → Tasks 3,6,7,8,10,14. ✅
- §2 решение «две модели по ролям» → Task 4. ✅ «Stateless» → Task 13 (без подмешивания истории). ✅ «MCP только для разработки» → инструменты Task 6/7 чисто HTTP. ✅

**Placeholder scan:** код приведён в каждом шаге; «add error handling» отсутствует — деградация реализована явно. ✅

**Type consistency:** `ToolResult/ResearchRequest/FinalReport` (Task 2) используются единообразно; `LLMClient.complete(role, messages, tools)` совпадает в Tasks 4/9/10/13/14; `Repository.get_cached/save` совпадают в Tasks 3/13. ✅

## Замечания по реальным API (проверить на этапе исполнения)

Эндпоинты и форматы ответов Perplexity (`/chat/completions`, поле `citations`) и Firecrawl (`/v1/scrape`, `data.markdown`) указаны по типовым контрактам. На этапе исполнения Task 6/7 свериться с актуальной документацией сервисов; тесты на respx-моках не зависят от реальных схем, но рантайм-парсинг (`data[...]`) при расхождении надо поправить — это локальная правка в `run()`.
