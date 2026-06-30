# Deploy-готовность — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Привести «Агент-разведчик» к боевой готовности: код-хардинг (лимит/SSRF скачивания, Apify async-run+polling), preflight-проверки, прод-фиксы (утечка RateLimiter, None-guard), Docker-артефакты (ffmpeg + предзагрузка модели), раннбук релиза.

**Architecture:** Точечные обратносовместимые изменения в существующих модулях + новый `bot/preflight.py` + Docker-файлы + `DEPLOY.md`. Все runtime-изменения покрыты юнит-тестами на фейках/respx; Docker-сборка и живой smoke верифицируются пользователем по чек-листу.

**Tech Stack:** Python 3.11+, httpx (async), pydantic/dataclass Settings, Docker (python:3.11-slim + ffmpeg + faster-whisper). Тесты: pytest, pytest-asyncio, respx.

## Global Constraints

- Python **3.11+**; весь сетевой I/O async (`httpx.AsyncClient`).
- Новые поля `Settings` — **с дефолтами в конце dataclass** (после `llm_max_retries`), не ломать позиционные `Settings(...)` в тестах.
- TDD: сначала падающий тест, затем минимальная реализация. Частые коммиты.
- Секреты в `.env`; поведение в `config/config.yaml`.
- Ядро не переписывается; изменения точечные и обратносовместимые.
- Тесты не ходят в сеть / не грузят модели / не вызывают ffmpeg / не спят реально — фейки, respx, инъекция `sleep`/`which`.
- Запуск тестов: `./.venv/Scripts/python.exe -m pytest`.
- SSRF-проверка блокирует литеральные приватные IP и `localhost` без DNS-резолва (DNS-rebind — вне охвата).

## File Structure

```
config/settings.py          + max_media_bytes, apify_poll_interval, apify_use_async, db_path (дефолты в конце)
config/config.yaml          + соответствующие поля
tools/video/media.py        download_media: max_bytes + SSRF-guard
tools/video/apify_client.py + _run_async (polling); run_actor диспетчеризует по use_async
bot/middleware.py           RateLimiter eviction пустых очередей + None-guard from_user
bot/preflight.py            НОВЫЙ: check_environment(settings) -> list[str]
bot/main.py                 ApifyClient(use_async/poll_interval), Repository(settings.db_path), preflight-лог
Dockerfile                  НОВЫЙ
docker-compose.yml          НОВЫЙ
.dockerignore               НОВЫЙ
docs/superpowers/DEPLOY.md  НОВЫЙ: раннбук + чек-лист
tests/...                   по каждому код-изменению
```

---

### Task 1: Конфиг deploy-полей

**Files:**
- Modify: `config/settings.py`
- Modify: `config/config.yaml`
- Test: `tests/test_settings_deploy.py`

**Interfaces:**
- Produces: новые поля `Settings` (с дефолтами): `max_media_bytes: int = 52428800`, `apify_poll_interval: int = 5`, `apify_use_async: bool = True`, `db_path: str = "scout.sqlite3"`. `load_settings` заполняет: `db_path` из `os.getenv("DB_PATH", "scout.sqlite3")`; остальные — из `config.yaml` (`max_media_bytes` top-level или секция `video`; `apify_poll_interval`/`apify_use_async` из секции `video`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_settings_deploy.py
from config.settings import load_settings


def test_deploy_settings_loaded(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n"
        "max_media_bytes: 1234\n"
        "video:\n  apify_poll_interval: 9\n  apify_use_async: false\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\nDB_PATH=data/scout.sqlite3\n",
        encoding="utf-8",
    )
    s = load_settings(str(cfg), str(env))
    assert s.max_media_bytes == 1234
    assert s.apify_poll_interval == 9
    assert s.apify_use_async is False
    assert s.db_path == "data/scout.sqlite3"


def test_deploy_settings_defaults(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\n",
        encoding="utf-8",
    )
    s = load_settings(str(cfg), str(env))
    assert s.max_media_bytes == 52428800
    assert s.apify_use_async is True
    assert s.db_path == "scout.sqlite3"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_settings_deploy.py -v`
Expected: FAIL (AttributeError: 'Settings' object has no attribute 'max_media_bytes').

- [ ] **Step 3: Add fields to Settings (at the very end of the dataclass)**

В `config/settings.py` добавить после `llm_max_retries: int = 1`:

```python
    max_media_bytes: int = 52428800
    apify_poll_interval: int = 5
    apify_use_async: bool = True
    db_path: str = "scout.sqlite3"
```

- [ ] **Step 4: Populate in load_settings**

В `config/settings.py`, внутри `return Settings(...)`, после последнего существующего поля добавить:

```python
        max_media_bytes=int(cfg.get("max_media_bytes", cfg.get("video", {}).get("max_media_bytes", 52428800))),
        apify_poll_interval=int(cfg.get("video", {}).get("apify_poll_interval", 5)),
        apify_use_async=bool(cfg.get("video", {}).get("apify_use_async", True)),
        db_path=os.getenv("DB_PATH", "scout.sqlite3"),
```

- [ ] **Step 5: Update config.yaml**

В `config/config.yaml` добавить top-level `max_media_bytes` и в секцию `video` два поля:

```yaml
max_media_bytes: 52428800
```
и под существующей секцией `video:` добавить строки:
```yaml
  apify_poll_interval: 5
  apify_use_async: true
```

- [ ] **Step 6: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_settings_deploy.py -v`
Expected: PASS

- [ ] **Step 7: Full suite**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: no regressions (новые поля с дефолтами).

- [ ] **Step 8: Commit**

```bash
git add config/settings.py config/config.yaml tests/test_settings_deploy.py
git commit -m "feat(deploy): config fields max_media_bytes/apify_poll/use_async/db_path"
```

---

### Task 2: download_media — лимит размера + SSRF-guard

**Files:**
- Modify: `tools/video/media.py`
- Test: `tests/test_media_hardening.py`

**Interfaces:**
- Consumes: ничего нового.
- Produces: `download_media(url: str, timeout: int = 60, max_bytes: int | None = None) -> str` — валидирует URL (схема http/https; не localhost/приватный литеральный IP) до сети; прерывает стрим при превышении `max_bytes`, чистит temp, бросает `ValueError`. Хелпер `_check_url_safe(url: str) -> None` (бросает `ValueError` при небезопасном URL).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_media_hardening.py
import os
import httpx
import pytest
import respx
from tools.video import media


@pytest.mark.asyncio
async def test_rejects_non_http_scheme():
    with pytest.raises(ValueError):
        await media.download_media("ftp://example.com/v.mp4")


@pytest.mark.asyncio
async def test_rejects_localhost():
    with pytest.raises(ValueError):
        await media.download_media("http://localhost/v.mp4")


@pytest.mark.asyncio
async def test_rejects_private_ip():
    with pytest.raises(ValueError):
        await media.download_media("http://127.0.0.1/v.mp4")
    with pytest.raises(ValueError):
        await media.download_media("http://10.0.0.5/v.mp4")


@pytest.mark.asyncio
@respx.mock
async def test_oversize_aborts_and_cleans(monkeypatch):
    import tempfile as _tf
    captured = {}
    real = _tf.mkstemp
    def fake_mkstemp(*a, **k):
        fd, path = real(*a, **k)
        captured["path"] = path
        return fd, path
    monkeypatch.setattr(_tf, "mkstemp", fake_mkstemp)
    respx.get("http://example.com/big.mp4").mock(
        return_value=httpx.Response(200, content=b"X" * 1000)
    )
    with pytest.raises(ValueError):
        await media.download_media("http://example.com/big.mp4", max_bytes=100)
    assert not os.path.exists(captured["path"])


@pytest.mark.asyncio
@respx.mock
async def test_public_url_within_cap_succeeds():
    respx.get("http://example.com/ok.mp4").mock(
        return_value=httpx.Response(200, content=b"DATA")
    )
    path = await media.download_media("http://example.com/ok.mp4", max_bytes=1000)
    try:
        with open(path, "rb") as f:
            assert f.read() == b"DATA"
    finally:
        os.remove(path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_media_hardening.py -v`
Expected: FAIL (non-http scheme not rejected / TypeError on max_bytes).

- [ ] **Step 3: Implement**

Заменить содержимое `tools/video/media.py` на:

```python
import ipaddress
import os
import tempfile
from urllib.parse import urlparse

import httpx


def _check_url_safe(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"небезопасная схема URL: {parsed.scheme!r}")
    host = parsed.hostname
    if not host:
        raise ValueError("URL без хоста")
    if host.lower() == "localhost":
        raise ValueError("отклонён localhost")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return  # хостнейм (не литеральный IP) — DNS-резолв вне охвата
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
        raise ValueError(f"отклонён приватный/служебный IP: {host}")


async def download_media(url: str, timeout: int = 60, max_bytes: int | None = None) -> str:
    _check_url_safe(url)
    fd, path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                written = 0
                with open(path, "wb") as out:
                    async for chunk in resp.aiter_bytes():
                        written += len(chunk)
                        if max_bytes is not None and written > max_bytes:
                            raise ValueError(f"превышен лимит размера {max_bytes} байт")
                        out.write(chunk)
    except BaseException:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return path
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_media_hardening.py -v`
Expected: PASS

- [ ] **Step 5: Wire the cap into the processor (иначе cap — мёртвый код в проде)**

`tools/video/processor.py` вызывает `download_media` дважды БЕЗ `max_bytes`. Прокинуть лимит из настроек (у функции `process_video` уже есть параметр `settings`). Заменить ОБА вхождения
```python
            media_path = await media_mod.download_media(item.download_url)
```
на
```python
            media_path = await media_mod.download_media(item.download_url, max_bytes=settings.max_media_bytes)
```
(их два: ветка транскрипта по `download_url` и ветка визуала «если медиа не скачано»).

- [ ] **Step 6: Full suite (existing media + processor tests still green)**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_media.py tests/test_media_hardening.py tests/test_video_processor.py -q`
Expected: PASS (старый `test_video_media.py` использует `http://cdn/...` — хостнейм, не блокируется; processor-тест идёт по captions-пути без скачивания, `max_bytes` не мешает).

- [ ] **Step 7: Commit**

```bash
git add tools/video/media.py tools/video/processor.py tests/test_media_hardening.py
git commit -m "feat(deploy): media size cap + SSRF guard, wired into processor"
```

---

### Task 3: Apify async-run + polling

**Files:**
- Modify: `tools/video/apify_client.py`
- Test: `tests/test_apify_async.py`

**Interfaces:**
- Consumes: ничего нового.
- Produces: `ApifyClient(token, timeout=290, poll_interval=5, use_async=False)`. Новый `_run_async(actor_id, run_input, sleep=None) -> list[dict]`. `run_actor` диспетчеризует: при `use_async=True` → `_run_async`, иначе прежняя sync-логика (вынести в `_run_sync`). Существующий `run_actor`-контракт для sync-вызовов сохранён (use_async по умолчанию False).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_apify_async.py
import httpx
import pytest
import respx
from tools.video.apify_client import ApifyClient


async def _no_sleep(_):
    return None


@pytest.mark.asyncio
@respx.mock
async def test_run_async_polls_until_success():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "RUN1", "defaultDatasetId": "DS1"}})
    )
    status_route = respx.get("https://api.apify.com/v2/actor-runs/RUN1")
    status_route.side_effect = [
        httpx.Response(200, json={"data": {"status": "RUNNING"}}),
        httpx.Response(200, json={"data": {"status": "SUCCEEDED"}}),
    ]
    respx.get("https://api.apify.com/v2/datasets/DS1/items").mock(
        return_value=httpx.Response(200, json=[{"id": "1"}, {"id": "2"}])
    )
    client = ApifyClient("tok", timeout=100, poll_interval=1)
    items = await client._run_async("o~a", {"q": "x"}, sleep=_no_sleep)
    assert items == [{"id": "1"}, {"id": "2"}]


@pytest.mark.asyncio
@respx.mock
async def test_run_async_failed_status_returns_empty():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "R", "defaultDatasetId": "D"}})
    )
    respx.get("https://api.apify.com/v2/actor-runs/R").mock(
        return_value=httpx.Response(200, json={"data": {"status": "FAILED"}})
    )
    client = ApifyClient("tok", timeout=100, poll_interval=1)
    assert await client._run_async("o~a", {}, sleep=_no_sleep) == []


@pytest.mark.asyncio
@respx.mock
async def test_run_async_timeout_returns_empty():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "R", "defaultDatasetId": "D"}})
    )
    respx.get("https://api.apify.com/v2/actor-runs/R").mock(
        return_value=httpx.Response(200, json={"data": {"status": "RUNNING"}})
    )
    # timeout=2, poll_interval=1 → не более 2 опросов, затем []
    client = ApifyClient("tok", timeout=2, poll_interval=1)
    assert await client._run_async("o~a", {}, sleep=_no_sleep) == []


@pytest.mark.asyncio
@respx.mock
async def test_run_actor_dispatches_to_async_when_flag_set():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "R", "defaultDatasetId": "D"}})
    )
    respx.get("https://api.apify.com/v2/actor-runs/R").mock(
        return_value=httpx.Response(200, json={"data": {"status": "SUCCEEDED"}})
    )
    respx.get("https://api.apify.com/v2/datasets/D/items").mock(
        return_value=httpx.Response(200, json=[{"ok": 1}])
    )
    client = ApifyClient("tok", timeout=100, poll_interval=1, use_async=True)
    # run_actor должен уйти в async-ветку; sleep тут реальный, но статус сразу SUCCEEDED → без ожидания
    items = await client.run_actor("o~a", {})
    assert items == [{"ok": 1}]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_apify_async.py -v`
Expected: FAIL (AttributeError: '_run_async' / TypeError on use_async).

- [ ] **Step 3: Implement**

Заменить содержимое `tools/video/apify_client.py` на:

```python
import asyncio

import httpx

_BASE = "https://api.apify.com/v2"
_TERMINAL = {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT", "TIMING-OUT"}


class ApifyClient:
    def __init__(self, token: str, timeout: int = 290, poll_interval: int = 5, use_async: bool = False) -> None:
        self._token = token
        self._timeout = timeout
        self._poll_interval = poll_interval
        self._use_async = use_async

    async def run_actor(self, actor_id: str, run_input: dict) -> list[dict]:
        if self._use_async:
            return await self._run_async(actor_id, run_input)
        return await self._run_sync(actor_id, run_input)

    async def _run_sync(self, actor_id: str, run_input: dict) -> list[dict]:
        url = f"{_BASE}/acts/{actor_id}/run-sync-get-dataset-items"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, params={"token": self._token}, json=run_input)
            resp.raise_for_status()
            data = resp.json()
        return data if isinstance(data, list) else []

    async def _run_async(self, actor_id: str, run_input: dict, sleep=None) -> list[dict]:
        sleep = sleep or asyncio.sleep
        params = {"token": self._token}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            start = await client.post(f"{_BASE}/acts/{actor_id}/runs", params=params, json=run_input)
            start.raise_for_status()
            data = start.json().get("data", {})
            run_id = data.get("id")
            dataset_id = data.get("defaultDatasetId")
            if not run_id or not dataset_id:
                return []
            max_polls = max(1, self._timeout // max(1, self._poll_interval))
            status = None
            for _ in range(max_polls):
                r = await client.get(f"{_BASE}/actor-runs/{run_id}", params=params)
                r.raise_for_status()
                status = (r.json().get("data") or {}).get("status")
                if status in _TERMINAL:
                    break
                await sleep(self._poll_interval)
            if status != "SUCCEEDED":
                return []
            items = await client.get(f"{_BASE}/datasets/{dataset_id}/items", params=params)
            items.raise_for_status()
            body = items.json()
        return body if isinstance(body, list) else []
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_apify_async.py -v`
Expected: PASS

- [ ] **Step 5: Existing sync test still green**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_apify_client.py tests/test_apify_async.py -q`
Expected: PASS (sync-тесты конструируют `ApifyClient("tok")` → use_async=False → `_run_sync` бьёт run-sync-эндпоинт как раньше).

- [ ] **Step 6: Commit**

```bash
git add tools/video/apify_client.py tests/test_apify_async.py
git commit -m "feat(deploy): Apify async-run + polling for long runs"
```

---

### Task 4: RateLimiter eviction + None-guard

**Files:**
- Modify: `bot/middleware.py`
- Test: `tests/test_middleware.py`

**Interfaces:**
- Consumes: ничего нового.
- Produces: `RateLimiter.allow(user_id, now=None) -> bool` без авто-создания записей на чтение; пустые окна удаляются из `_events`. `ThrottleMiddleware.__call__` пропускает throttle при `event.from_user is None`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_middleware.py
import pytest
from bot.middleware import RateLimiter, ThrottleMiddleware


def test_rate_limiter_evicts_empty_window():
    rl = RateLimiter(per_min=2)
    assert rl.allow(1, now=1000.0) is True
    # окно истекло — повторный запрос; старое событие вычищено, словарь не копит мусор
    assert rl.allow(1, now=1100.0) is True
    assert set(rl._events.keys()) == {1}
    assert len(rl._events[1]) == 1  # только текущее событие


def test_rate_limiter_blocks_over_limit_and_keeps_window():
    rl = RateLimiter(per_min=2)
    assert rl.allow(1, now=1000.0) is True
    assert rl.allow(1, now=1000.0) is True
    assert rl.allow(1, now=1000.0) is False  # 3-й в окне → блок
    assert 1 in rl._events  # окно сохранено


def test_rate_limiter_no_phantom_keys_for_blocked_then_expired():
    rl = RateLimiter(per_min=1)
    assert rl.allow(5, now=1000.0) is True
    assert rl.allow(5, now=1000.0) is False
    # окно истекло, юзер вернулся → допущен, лишних ключей нет
    assert rl.allow(5, now=1100.0) is True
    assert set(rl._events.keys()) == {5}


@pytest.mark.asyncio
async def test_throttle_skips_when_no_from_user():
    mw = ThrottleMiddleware(per_min=1, max_concurrency=1)
    called = {}

    async def handler(event, data):
        called["ok"] = True
        return "done"

    class Evt:
        from_user = None

    result = await mw(handler, Evt(), {})
    assert result == "done"
    assert called.get("ok") is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_middleware.py -v`
Expected: FAIL (`test_rate_limiter_evicts_empty_window` — словарь сохраняет старое; None-guard — AttributeError на `Evt.from_user.id`).

- [ ] **Step 3: Implement**

Заменить содержимое `bot/middleware.py` на:

```python
import asyncio
import time
from collections import deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message


class RateLimiter:
    def __init__(self, per_min: int) -> None:
        self._per_min = per_min
        self._events: dict[int, deque[float]] = {}

    def allow(self, user_id: int, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        q = self._events.get(user_id)
        if q is None:
            q = deque()
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= self._per_min:
            self._events[user_id] = q  # окно сохраняем (в нём ещё есть события)
            return False
        q.append(now)
        self._events[user_id] = q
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
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)
        if not self._rl.allow(user.id):
            await event.answer("Слишком много запросов. Подождите минуту 🙏")
            return None
        async with self._sem:
            return await handler(event, data)
```

> Примечание: при `allow == True` запись содержит ровно события активного окна; пустые очереди не создаются (нет `defaultdict`-автосоздания на чтение, `.get` возвращает None). Запись остаётся, пока в окне есть событие; для DM-бота это ограничивает рост памяти активными юзерами.

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_middleware.py -v`
Expected: PASS

- [ ] **Step 5: Full suite**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: no regressions.

- [ ] **Step 6: Commit**

```bash
git add bot/middleware.py tests/test_middleware.py
git commit -m "fix(deploy): RateLimiter empty-window eviction + None from_user guard"
```

---

### Task 5: Preflight-проверки

**Files:**
- Create: `bot/preflight.py`
- Test: `tests/test_preflight.py`

**Interfaces:**
- Consumes: `Settings` (поля `apify_token`).
- Produces: `bot.preflight.check_environment(settings, which=None) -> list[str]` — список предупреждений (не падает). `which` инъектируется в тестах (по умолчанию `shutil.which`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_preflight.py
from config.settings import Settings
from bot.preflight import check_environment


def _s(apify_token=""):
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    apify_token=apify_token)


def test_warns_when_ffmpeg_missing():
    warns = check_environment(_s(apify_token="x"), which=lambda name: None)
    assert any("ffmpeg" in w.lower() for w in warns)


def test_warns_when_apify_token_empty():
    warns = check_environment(_s(apify_token=""), which=lambda name: "/usr/bin/ffmpeg")
    assert any("apify" in w.lower() for w in warns)


def test_no_warnings_when_all_present():
    warns = check_environment(_s(apify_token="x"), which=lambda name: "/usr/bin/ffmpeg")
    assert warns == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_preflight.py -v`
Expected: FAIL (ModuleNotFoundError: bot.preflight).

- [ ] **Step 3: Implement**

`bot/preflight.py`:

```python
import shutil


def check_environment(settings, which=None) -> list[str]:
    which = which or shutil.which
    warnings: list[str] = []
    if which("ffmpeg") is None:
        warnings.append(
            "ffmpeg не найден в PATH — видео-визуал и локальная транскрибация (Whisper) "
            "будут деградировать; текстовые связки работают."
        )
    if not settings.apify_token:
        warnings.append(
            "APIFY_TOKEN пуст — видео-связки (analyze_videos) и разведцепь L3 не будут "
            "собирать видео."
        )
    return warnings
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_preflight.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add bot/preflight.py tests/test_preflight.py
git commit -m "feat(deploy): startup preflight checks (ffmpeg, apify token)"
```

---

### Task 6: Проводка в main.py

**Files:**
- Modify: `bot/main.py`
- Test: (smoke) — импорт-проверка в шагах

**Interfaces:**
- Consumes: `Settings.apify_use_async/apify_poll_interval/db_path` (Task 1), `check_environment` (Task 5), `ApifyClient(... use_async, poll_interval)` (Task 3).
- Produces: рабочая прод-сборка с preflight-логом, async-Apify и персист-путём БД.

- [ ] **Step 1: Apply main.py changes**

В `bot/main.py`:

1) Добавить импорт preflight (рядом с другими `from bot...`):
```python
from bot.preflight import check_environment
```

2) Заменить строку создания репозитория
```python
    repo = Repository("scout.sqlite3")
```
на путь из настроек:
```python
    repo = Repository(settings.db_path)
```

3) Заменить создание `ApifyClient`:
```python
    apify = ApifyClient(settings.apify_token, timeout=settings.apify_timeout)
```
на:
```python
    apify = ApifyClient(
        settings.apify_token,
        timeout=settings.apify_timeout,
        poll_interval=settings.apify_poll_interval,
        use_async=settings.apify_use_async,
    )
```

4) Сразу после `settings = load_settings()` (до создания repo) добавить preflight-лог:
```python
    for _warn in check_environment(settings):
        logging.warning("preflight: %s", _warn)
```

- [ ] **Step 2: Import smoke**

Run: `./.venv/Scripts/python.exe -c "import bot.main, bot.preflight; print('wiring OK')"`
Expected: `wiring OK`

- [ ] **Step 3: Full suite (no regressions)**

Run: `./.venv/Scripts/python.exe -m pytest -q -W error::DeprecationWarning`
Expected: all pass, pristine.

- [ ] **Step 4: Commit**

```bash
git add bot/main.py
git commit -m "feat(deploy): wire preflight, async Apify, db_path into main"
```

---

### Task 7: Docker-артефакты

**Files:**
- Create: `Dockerfile`, `docker-compose.yml`, `.dockerignore`
- Test: `tests/test_docker_artifacts.py` (структурная проверка содержимого)

**Interfaces:**
- Produces: Docker-сборка (ffmpeg + предзагрузка модели), compose с persist-volume.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_docker_artifacts.py
from pathlib import Path


def test_dockerfile_has_ffmpeg_and_model_preload():
    df = Path("Dockerfile").read_text(encoding="utf-8")
    assert "ffmpeg" in df
    assert "WhisperModel" in df          # предзагрузка модели на build
    assert "bot.main" in df               # запуск бота


def test_compose_has_envfile_and_volume():
    c = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "env_file" in c
    assert "/app/data" in c               # persist volume для SQLite
    assert "restart" in c


def test_dockerignore_excludes_venv_and_git():
    di = Path(".dockerignore").read_text(encoding="utf-8")
    assert ".venv" in di
    assert ".git" in di
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_docker_artifacts.py -v`
Expected: FAIL (FileNotFoundError: Dockerfile).

- [ ] **Step 3: Create Dockerfile**

`Dockerfile`:

```dockerfile
FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Предзагрузка модели faster-whisper в образ — детерминированный холодный старт
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('base')"

COPY . .

CMD ["python", "-m", "bot.main"]
```

- [ ] **Step 4: Create docker-compose.yml**

`docker-compose.yml`:

```yaml
services:
  bot:
    build: .
    env_file: .env
    environment:
      - DB_PATH=/app/data/scout.sqlite3
    volumes:
      - ./data:/app/data
    restart: unless-stopped
```

- [ ] **Step 5: Create .dockerignore**

`.dockerignore`:

```
.venv/
.git/
.gitignore
tests/
docs/
.superpowers/
.pytest_cache/
__pycache__/
*.pyc
*.sqlite3
.env
```

- [ ] **Step 6: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_docker_artifacts.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add Dockerfile docker-compose.yml .dockerignore tests/test_docker_artifacts.py
git commit -m "feat(deploy): Docker artifacts (ffmpeg, model preload, persist volume)"
```

---

### Task 8: Раннбук релиза DEPLOY.md

**Files:**
- Create: `docs/superpowers/DEPLOY.md`

**Interfaces:**
- Produces: документ для боевого запуска + чек-лист живой верификации.

- [ ] **Step 1: Create DEPLOY.md**

Создать `docs/superpowers/DEPLOY.md` с содержимым:

```markdown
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

- Apify sync-вызов ограничен ~300с; включён async-режим с polling
  (`apify_use_async: true`, `apify_poll_interval`) — для длинных прогонов.
- SSRF: `download_media` блокирует литеральные приватные IP и localhost;
  DNS-rebind не покрыт (источники приходят из Apify, доверенная граница).
- Размер скачиваемого медиа ограничен `max_media_bytes` (50 МБ по умолчанию).
```

- [ ] **Step 2: Verify file exists and renders**

Run: `./.venv/Scripts/python.exe -c "import pathlib; t=pathlib.Path('docs/superpowers/DEPLOY.md').read_text(encoding='utf-8'); assert 'Чек-лист' in t and 'Apify-схем' in t; print('DEPLOY.md OK')"`
Expected: `DEPLOY.md OK`

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/DEPLOY.md
git commit -m "docs(deploy): release runbook with live-verification checklist"
```

---

## Открытые блокеры до боевого (в чек-листе DEPLOY.md)

- Сверка фактических Apify-схем YouTube/TikTok на живом токене + правка адаптеров при расхождении (единственный код-блокер, требующий живых ключей).
- Подтверждение реального `model_vision` id сквозь OpenRouter.

## Вне охвата

Webhook-режим, миграция на Supabase/Postgres, CI/CD, метрики/healthcheck. DNS-rebind-защита в SSRF. Фоновая чистка вечно-молчащих юзеров в RateLimiter.
