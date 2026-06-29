# Связка 3 — Видеоаналитика — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Добавить боту разбор видео из соцсетей: композитный инструмент `analyze_videos` (поиск через Apify → транскрипт через нативные субтитры/локальный Whisper → визуал через ffmpeg+vision → синтез хуков/смыслов), встроенный в существующий tool-calling loop.

**Architecture:** Изолированный подпакет `tools/video/` с реестром платформенных адаптеров (YouTube + TikTok в итерации 1). Результат — обычный `ToolResult`, поэтому assembler/delivery/loop не переписываются. Тяжёлые шаги (локальный Whisper, vision) сериализуются семафором; видео-путь получает длинный таймаут и прогресс-сообщение.

**Tech Stack:** Python 3.11+, httpx (Apify + скачивание медиа), faster-whisper (локальный ASR), ffmpeg (кадры), OpenRouter vision-модель, pydantic v2, aiosqlite (кэш). Тесты: pytest, pytest-asyncio, respx.

## Global Constraints

- Python **3.11+**; весь сетевой I/O — async (`httpx.AsyncClient`). CPU-bound (Whisper, ffmpeg) — через `asyncio.to_thread`.
- LLM и vision — только через OpenRouter (OpenAI-совместимый SDK). Никаких прямых вызовов OpenAI.
- Контракты между модулями — pydantic v2 модели из `core/models.py`. Имена и типы менять нельзя.
- TDD: сначала падающий тест, затем минимальная реализация. Частые коммиты.
- Секреты только в `.env`; поведение — в `config/config.yaml`.
- Ядро бота (orchestrator/loop, assembler, bot/delivery, bot/middleware) НЕ переписывается — видео встраивается как ещё один инструмент.
- Новые поля `Settings` добавляются **с дефолтами в конце dataclass**, чтобы не ломать существующие позиционные `Settings(...)` в тестах.
- Запуск тестов: `./.venv/Scripts/python.exe -m pytest`.
- Тесты НЕ загружают реальную модель Whisper, не дёргают сеть и ffmpeg — всё через фейки/respx/инъекцию.

## File Structure

```
core/models.py                + VideoItem, VideoAnalysis
config/settings.py            + видео-поля (дефолты в конце)
config/config.yaml            + model_vision/model_processor + секция video
storage/repository.py         + cache_get_json / cache_put_json (generic JSON-кэш)
llm/client.py                 + роли "vision", "processor"
requirements.txt              + faster-whisper
.env.example                  + APIFY_TOKEN
tools/video/__init__.py
tools/video/apify_client.py   ApifyClient.run_actor
tools/video/adapters/__init__.py
tools/video/adapters/base.py  PlatformAdapter (Protocol)
tools/video/adapters/youtube.py
tools/video/adapters/tiktok.py
tools/video/adapters/registry.py  AdapterRegistry
tools/video/media.py          download_media
tools/video/transcribe.py     Transcriber + FasterWhisperTranscriber
tools/video/frames.py         extract_keyframes
tools/video/vision.py         analyze_frames
tools/video/processor.py      process_video
tools/video/tool.py           AnalyzeVideosTool
orchestrator/classifier.py    + looks_like_video_intent
bot/pipeline.py               выбор таймаута по видео-интенту
bot/handlers.py               прогресс-сообщение на видео-интенте
bot/main.py                   сборка видео-инструмента в реестр
orchestrator/loop.py          + правило про analyze_videos в _SYSTEM
tests/...                     по модулю
```

---

### Task 1: Конфиг видео и зависимости

**Files:**
- Modify: `config/settings.py`
- Modify: `config/config.yaml`
- Modify: `.env.example`
- Modify: `requirements.txt`
- Test: `tests/test_settings_video.py`

**Interfaces:**
- Produces: новые поля `Settings` (все с дефолтами): `apify_token: str`, `youtube_actor_id: str`, `tiktok_actor_id: str`, `model_vision: str`, `model_processor: str`, `whisper_model: str`, `whisper_concurrency: int`, `vision_frames: int`, `max_videos_per_request: int`, `min_views: int`, `video_request_timeout: int`, `apify_timeout: int`. `load_settings` заполняет их из `config.yaml`/`.env`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_settings_video.py
from config.settings import load_settings


def test_video_settings_loaded(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "model_vision: mv\nmodel_processor: mp\n"
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n"
        "video:\n  whisper_model: small\n  whisper_concurrency: 1\n  vision_frames: 4\n"
        "  max_videos_per_request: 3\n  min_views: 1000\n  video_request_timeout: 600\n"
        "  apify_timeout: 290\n  youtube_actor_id: yt/act\n  tiktok_actor_id: tt/act\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\nAPIFY_TOKEN=apk\n",
        encoding="utf-8",
    )
    s = load_settings(str(cfg), str(env))
    assert s.apify_token == "apk"
    assert s.model_vision == "mv"
    assert s.model_processor == "mp"
    assert s.whisper_model == "small"
    assert s.vision_frames == 4
    assert s.max_videos_per_request == 3
    assert s.min_views == 1000
    assert s.video_request_timeout == 600
    assert s.youtube_actor_id == "yt/act"
    assert s.tiktok_actor_id == "tt/act"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_settings_video.py -v`
Expected: FAIL (AttributeError: 'Settings' object has no attribute 'apify_token' / TypeError на лишних полях).

- [ ] **Step 3: Add fields to Settings dataclass (with defaults, at the end)**

В `config/settings.py` добавить после `multi_question_marks: int`:

```python
    apify_token: str = ""
    youtube_actor_id: str = "streamers/youtube-scraper"
    tiktok_actor_id: str = "clockworks/tiktok-scraper"
    model_vision: str = ""
    model_processor: str = ""
    whisper_model: str = "base"
    whisper_concurrency: int = 1
    vision_frames: int = 4
    max_videos_per_request: int = 3
    min_views: int = 0
    video_request_timeout: int = 600
    apify_timeout: int = 290
```

- [ ] **Step 4: Populate them in load_settings**

В `config/settings.py`, внутри `return Settings(...)`, добавить (после `multi_question_marks=...`):

```python
        apify_token=os.getenv("APIFY_TOKEN", ""),
        youtube_actor_id=cfg.get("video", {}).get("youtube_actor_id", "streamers/youtube-scraper"),
        tiktok_actor_id=cfg.get("video", {}).get("tiktok_actor_id", "clockworks/tiktok-scraper"),
        model_vision=cfg.get("model_vision", ""),
        model_processor=cfg.get("model_processor", ""),
        whisper_model=cfg.get("video", {}).get("whisper_model", "base"),
        whisper_concurrency=int(cfg.get("video", {}).get("whisper_concurrency", 1)),
        vision_frames=int(cfg.get("video", {}).get("vision_frames", 4)),
        max_videos_per_request=int(cfg.get("video", {}).get("max_videos_per_request", 3)),
        min_views=int(cfg.get("video", {}).get("min_views", 0)),
        video_request_timeout=int(cfg.get("video", {}).get("video_request_timeout", 600)),
        apify_timeout=int(cfg.get("video", {}).get("apify_timeout", 290)),
```

- [ ] **Step 5: Update config.yaml, .env.example, requirements.txt**

В `config/config.yaml` добавить:

```yaml
model_vision: "openai/gpt-4o"
model_processor: "openai/gpt-4o"
video:
  whisper_model: "base"
  whisper_concurrency: 1
  vision_frames: 4
  max_videos_per_request: 3
  min_views: 0
  video_request_timeout: 600
  apify_timeout: 290
  youtube_actor_id: "streamers/youtube-scraper"
  tiktok_actor_id: "clockworks/tiktok-scraper"
```

В `.env.example` добавить строку:

```
APIFY_TOKEN=
```

В `requirements.txt` добавить строку:

```
faster-whisper>=1.0
```

- [ ] **Step 5b: Установить faster-whisper в .venv**

Run: `./.venv/Scripts/python.exe -m pip install "faster-whisper>=1.0"`
Expected: установка успешна (тесты модель не импортируют, но прод-зависимость ставим сразу по требованию).
Затем проверить импорт пакета: `./.venv/Scripts/python.exe -c "import faster_whisper; print('faster-whisper OK')"`
Expected: `faster-whisper OK`.

- [ ] **Step 6: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_settings_video.py -v`
Expected: PASS

- [ ] **Step 7: Verify existing suite still green**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: все прежние тесты проходят (новые поля имеют дефолты → позиционные `Settings(...)` не сломаны).

- [ ] **Step 8: Commit**

```bash
git add config/settings.py config/config.yaml .env.example requirements.txt tests/test_settings_video.py
git commit -m "feat(video): config fields and faster-whisper dependency"
```

---

### Task 2: Контракты данных VideoItem / VideoAnalysis

**Files:**
- Modify: `core/models.py`
- Test: `tests/test_video_models.py`

**Interfaces:**
- Produces: `core.models.VideoItem(platform, video_id, url, download_url=None, title="", caption="", views=0, author="", duration=None, captions_text=None)`; `core.models.VideoAnalysis(platform, video_id, url, views=0, transcript="", visual_notes="", hooks=[], meanings="")`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_models.py
from core.models import VideoItem, VideoAnalysis


def test_video_item_defaults():
    it = VideoItem(platform="youtube", video_id="abc", url="http://y/abc")
    assert it.download_url is None
    assert it.captions_text is None
    assert it.views == 0


def test_video_analysis_defaults():
    a = VideoAnalysis(platform="tiktok", video_id="z", url="http://t/z")
    assert a.hooks == []
    assert a.transcript == ""
    assert a.meanings == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_models.py -v`
Expected: FAIL (ImportError: cannot import name 'VideoItem').

- [ ] **Step 3: Add models**

В `core/models.py` добавить в конец файла:

```python
class VideoItem(BaseModel):
    platform: str
    video_id: str
    url: str
    download_url: str | None = None
    title: str = ""
    caption: str = ""
    views: int = 0
    author: str = ""
    duration: float | None = None
    captions_text: str | None = None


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

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_models.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add core/models.py tests/test_video_models.py
git commit -m "feat(video): VideoItem and VideoAnalysis contracts"
```

---

### Task 3: Generic JSON-кэш в Repository

**Files:**
- Modify: `storage/repository.py`
- Test: `tests/test_repository_video_cache.py`

**Interfaces:**
- Consumes: существующая таблица `cache(query_hash, report, created_at)`.
- Produces: `Repository.cache_get_json(key: str, ttl: int, now: float | None = None) -> dict | None`; `Repository.cache_put_json(key: str, value: dict, now: float | None = None) -> None`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_repository_video_cache.py
import pytest
from storage.repository import Repository


@pytest.mark.asyncio
async def test_json_cache_roundtrip_and_ttl(tmp_path):
    repo = Repository(str(tmp_path / "db.sqlite3"))
    await repo.init()
    assert await repo.cache_get_json("video:youtube:a", ttl=100, now=1000.0) is None
    await repo.cache_put_json("video:youtube:a", {"x": 1}, now=1000.0)
    assert await repo.cache_get_json("video:youtube:a", ttl=100, now=1050.0) == {"x": 1}
    # просрочка
    assert await repo.cache_get_json("video:youtube:a", ttl=100, now=2000.0) is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_repository_video_cache.py -v`
Expected: FAIL (AttributeError: 'Repository' object has no attribute 'cache_get_json').

- [ ] **Step 3: Implement generic JSON cache**

В `storage/repository.py` добавить `import json` в начало (рядом с `import hashlib`), затем в класс `Repository` добавить методы:

```python
    async def cache_get_json(self, key: str, ttl: int, now: float | None = None) -> dict | None:
        now = time.time() if now is None else now
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT report, created_at FROM cache WHERE query_hash = ?", (key,)
            ) as cur:
                row = await cur.fetchone()
        if row is None:
            return None
        value_json, created_at = row
        if now - created_at > ttl:
            return None
        return json.loads(value_json)

    async def cache_put_json(self, key: str, value: dict, now: float | None = None) -> None:
        now = time.time() if now is None else now
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO cache (query_hash, report, created_at) VALUES (?, ?, ?)",
                (key, json.dumps(value), now),
            )
            await db.commit()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_repository_video_cache.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add storage/repository.py tests/test_repository_video_cache.py
git commit -m "feat(video): generic JSON cache in Repository"
```

---

### Task 4: Apify-клиент

**Files:**
- Create: `tools/video/__init__.py` (пустой), `tools/video/apify_client.py`
- Test: `tests/test_apify_client.py`

**Interfaces:**
- Produces: `tools.video.apify_client.ApifyClient(token: str, timeout: int = 290)` с `async run_actor(actor_id: str, run_input: dict) -> list[dict]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_apify_client.py
import httpx
import pytest
import respx
from tools.video.apify_client import ApifyClient


@pytest.mark.asyncio
@respx.mock
async def test_run_actor_returns_items():
    route = respx.post(
        "https://api.apify.com/v2/acts/yt~act/run-sync-get-dataset-items"
    ).mock(return_value=httpx.Response(200, json=[{"id": "1"}, {"id": "2"}]))
    client = ApifyClient("tok", timeout=10)
    items = await client.run_actor("yt~act", {"q": "x"})
    assert items == [{"id": "1"}, {"id": "2"}]
    assert route.called


@pytest.mark.asyncio
@respx.mock
async def test_run_actor_non_list_becomes_empty():
    respx.post(
        "https://api.apify.com/v2/acts/a/run-sync-get-dataset-items"
    ).mock(return_value=httpx.Response(200, json={"error": "x"}))
    client = ApifyClient("tok")
    assert await client.run_actor("a", {}) == []
```

> Примечание: actor_id в Apify пишется как `owner~name` в путях URL (слэш заменяется на `~`). Адаптеры (Task 5/6) приводят `owner/name` к `owner~name` перед вызовом.

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_apify_client.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.apify_client).

- [ ] **Step 3: Implement**

Создать пустой `tools/video/__init__.py`. Создать `tools/video/apify_client.py`:

```python
import httpx

_BASE = "https://api.apify.com/v2"


class ApifyClient:
    def __init__(self, token: str, timeout: int = 290) -> None:
        self._token = token
        self._timeout = timeout

    async def run_actor(self, actor_id: str, run_input: dict) -> list[dict]:
        url = f"{_BASE}/acts/{actor_id}/run-sync-get-dataset-items"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, params={"token": self._token}, json=run_input)
            resp.raise_for_status()
            data = resp.json()
        return data if isinstance(data, list) else []
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_apify_client.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/__init__.py tools/video/apify_client.py tests/test_apify_client.py
git commit -m "feat(video): Apify run-sync client"
```

---

### Task 5: Адаптер-протокол + YouTube + реестр адаптеров

**Files:**
- Create: `tools/video/adapters/__init__.py` (пустой), `tools/video/adapters/base.py`, `tools/video/adapters/youtube.py`, `tools/video/adapters/registry.py`
- Test: `tests/test_video_adapters.py`

**Interfaces:**
- Consumes: `ApifyClient.run_actor`, `core.models.VideoItem`.
- Produces:
  - `tools.video.adapters.base.PlatformAdapter` (Protocol): атрибуты `name: str`, `provides_captions: bool`; `async search(query: str, filters: dict) -> list[VideoItem]`.
  - `tools.video.adapters.youtube.YouTubeAdapter(client: ApifyClient, actor_id: str)` (`name="youtube"`, `provides_captions=True`).
  - `tools.video.adapters.registry.AdapterRegistry(adapters: list)` с `resolve(platform: str | None) -> list`, `names() -> list[str]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_adapters.py
import pytest
from core.models import VideoItem
from tools.video.adapters.youtube import YouTubeAdapter
from tools.video.adapters.registry import AdapterRegistry


class FakeApify:
    def __init__(self, items):
        self.items = items
        self.calls = []

    async def run_actor(self, actor_id, run_input):
        self.calls.append((actor_id, run_input))
        return self.items


@pytest.mark.asyncio
async def test_youtube_adapter_normalizes_with_captions():
    fake = FakeApify([{
        "id": "abc", "url": "http://y/abc", "title": "T",
        "viewCount": 1500, "channelName": "ch", "subtitles": "hello world",
    }])
    ad = YouTubeAdapter(fake, "owner/yt")
    items = await ad.search("topic", {"max_videos": 5})
    assert ad.name == "youtube"
    assert ad.provides_captions is True
    assert len(items) == 1
    it = items[0]
    assert isinstance(it, VideoItem)
    assert it.platform == "youtube"
    assert it.video_id == "abc"
    assert it.views == 1500
    assert it.captions_text == "hello world"
    # actor_id приведён к owner~name
    assert fake.calls[0][0] == "owner~yt"


def test_registry_resolve():
    class A:
        name = "youtube"
        provides_captions = True
    class B:
        name = "tiktok"
        provides_captions = False
    reg = AdapterRegistry([A(), B()])
    assert [a.name for a in reg.resolve("tiktok")] == ["tiktok"]
    assert reg.resolve(None) and len(reg.resolve(None)) == 2
    assert reg.resolve("unknown") == []
    assert set(reg.names()) == {"youtube", "tiktok"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_adapters.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.adapters.youtube).

- [ ] **Step 3: Implement base, youtube, registry**

Создать пустой `tools/video/adapters/__init__.py`.

`tools/video/adapters/base.py`:

```python
from typing import Protocol, runtime_checkable

from core.models import VideoItem


@runtime_checkable
class PlatformAdapter(Protocol):
    name: str
    provides_captions: bool

    async def search(self, query: str, filters: dict) -> list[VideoItem]: ...


def to_float(v) -> float | None:
    """Безопасное приведение значения поля актора к float (общее для адаптеров)."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
```

`tools/video/adapters/youtube.py`:

```python
from core.models import VideoItem
from tools.video.adapters.base import to_float


class YouTubeAdapter:
    name = "youtube"
    provides_captions = True

    def __init__(self, client, actor_id: str) -> None:
        self._client = client
        self._actor_id = actor_id.replace("/", "~")

    async def search(self, query: str, filters: dict) -> list[VideoItem]:
        run_input = {"searchKeywords": query, "maxResults": filters.get("max_videos", 3)}
        items = await self._client.run_actor(self._actor_id, run_input)
        out: list[VideoItem] = []
        for it in items:
            out.append(VideoItem(
                platform="youtube",
                video_id=str(it.get("id") or it.get("videoId") or ""),
                url=it.get("url", ""),
                download_url=it.get("downloadUrl"),
                title=it.get("title", ""),
                caption=it.get("description", "") or it.get("text", ""),
                views=int(it.get("viewCount") or 0),
                author=it.get("channelName", "") or it.get("author", ""),
                duration=to_float(it.get("durationSeconds")),
                captions_text=it.get("subtitles") or it.get("captions"),
            ))
        return out
```

`tools/video/adapters/registry.py`:

```python
class AdapterRegistry:
    def __init__(self, adapters: list) -> None:
        self._by_name = {a.name: a for a in adapters}

    def resolve(self, platform: str | None) -> list:
        if platform is None:
            return list(self._by_name.values())
        adapter = self._by_name.get(platform)
        return [adapter] if adapter is not None else []

    def names(self) -> list[str]:
        return list(self._by_name)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_adapters.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/adapters/ tests/test_video_adapters.py
git commit -m "feat(video): platform adapter protocol, YouTube adapter, registry"
```

---

### Task 6: Адаптер TikTok

**Files:**
- Create: `tools/video/adapters/tiktok.py`
- Test: `tests/test_tiktok_adapter.py`

**Interfaces:**
- Consumes: `ApifyClient.run_actor`, `core.models.VideoItem`.
- Produces: `tools.video.adapters.tiktok.TikTokAdapter(client, actor_id: str)` (`name="tiktok"`, `provides_captions=False`); заполняет `download_url`, `captions_text=None`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_tiktok_adapter.py
import pytest
from core.models import VideoItem
from tools.video.adapters.tiktok import TikTokAdapter


class FakeApify:
    def __init__(self, items):
        self.items = items
    async def run_actor(self, actor_id, run_input):
        return self.items


@pytest.mark.asyncio
async def test_tiktok_adapter_normalizes_with_download_url():
    fake = FakeApify([{
        "id": "t1", "webVideoUrl": "http://tt/t1", "text": "caption",
        "playCount": 2_000_000, "videoUrl": "http://cdn/t1.mp4",
    }])
    ad = TikTokAdapter(fake, "owner/tt")
    items = await ad.search("topic", {"max_videos": 3})
    assert ad.name == "tiktok"
    assert ad.provides_captions is False
    it = items[0]
    assert isinstance(it, VideoItem)
    assert it.platform == "tiktok"
    assert it.video_id == "t1"
    assert it.url == "http://tt/t1"
    assert it.download_url == "http://cdn/t1.mp4"
    assert it.views == 2_000_000
    assert it.captions_text is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_tiktok_adapter.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.adapters.tiktok).

- [ ] **Step 3: Implement**

`tools/video/adapters/tiktok.py`:

```python
from core.models import VideoItem
from tools.video.adapters.base import to_float


class TikTokAdapter:
    name = "tiktok"
    provides_captions = False

    def __init__(self, client, actor_id: str) -> None:
        self._client = client
        self._actor_id = actor_id.replace("/", "~")

    async def search(self, query: str, filters: dict) -> list[VideoItem]:
        run_input = {"searchQueries": [query], "resultsPerPage": filters.get("max_videos", 3)}
        items = await self._client.run_actor(self._actor_id, run_input)
        out: list[VideoItem] = []
        for it in items:
            media = it.get("mediaUrls")
            download_url = (media[0] if isinstance(media, list) and media else None) or it.get("videoUrl")
            author_meta = it.get("authorMeta")
            author = author_meta.get("name", "") if isinstance(author_meta, dict) else it.get("author", "")
            video_meta = it.get("videoMeta")
            duration = to_float(video_meta.get("duration")) if isinstance(video_meta, dict) else None
            out.append(VideoItem(
                platform="tiktok",
                video_id=str(it.get("id") or ""),
                url=it.get("webVideoUrl", "") or it.get("url", ""),
                download_url=download_url,
                title=it.get("text", ""),
                caption=it.get("text", ""),
                views=int(it.get("playCount") or it.get("diggCount") or 0),
                author=author,
                duration=duration,
                captions_text=None,
            ))
        return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_tiktok_adapter.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/adapters/tiktok.py tests/test_tiktok_adapter.py
git commit -m "feat(video): TikTok adapter"
```

---

### Task 7: Скачивание медиа

**Files:**
- Create: `tools/video/media.py`
- Test: `tests/test_video_media.py`

**Interfaces:**
- Produces: `tools.video.media.download_media(url: str, timeout: int = 60) -> str` — скачивает во временный `.mp4`-файл, возвращает путь.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_media.py
import os
import httpx
import pytest
import respx
from tools.video import media


@pytest.mark.asyncio
@respx.mock
async def test_download_media_writes_file():
    respx.get("http://cdn/v.mp4").mock(
        return_value=httpx.Response(200, content=b"BINARYDATA")
    )
    path = await media.download_media("http://cdn/v.mp4", timeout=5)
    try:
        assert os.path.exists(path)
        with open(path, "rb") as f:
            assert f.read() == b"BINARYDATA"
    finally:
        os.remove(path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_media.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.media).

- [ ] **Step 3: Implement**

`tools/video/media.py`:

```python
import os
import tempfile

import httpx


async def download_media(url: str, timeout: int = 60) -> str:
    fd, path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        async with client.stream("GET", url) as resp:
            resp.raise_for_status()
            with open(path, "wb") as out:
                async for chunk in resp.aiter_bytes():
                    out.write(chunk)
    return path
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_media.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/media.py tests/test_video_media.py
git commit -m "feat(video): media download to temp file"
```

---

### Task 8: Транскрайбер (локальный Whisper)

**Files:**
- Create: `tools/video/transcribe.py`
- Test: `tests/test_video_transcribe.py`

**Interfaces:**
- Produces:
  - `tools.video.transcribe.Transcriber` (Protocol): `async transcribe(media_path: str) -> str`.
  - `tools.video.transcribe.FasterWhisperTranscriber(model_size="base", concurrency=1, model_loader=None)` — лениво грузит модель через `model_loader()` (по умолчанию импортирует `faster_whisper.WhisperModel`), прогон в `asyncio.to_thread` под семафором.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_transcribe.py
import pytest
from tools.video.transcribe import FasterWhisperTranscriber


class FakeSeg:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self):
        self.calls = 0
    def transcribe(self, path):
        self.calls += 1
        return ([FakeSeg(" hello"), FakeSeg("world ")], {"language": "en"})


@pytest.mark.asyncio
async def test_transcriber_joins_segments_and_loads_once():
    model = FakeModel()
    loads = {"n": 0}
    def loader():
        loads["n"] += 1
        return model
    tr = FasterWhisperTranscriber(model_size="base", concurrency=1, model_loader=loader)
    assert await tr.transcribe("/tmp/a.mp4") == "hello world"
    assert await tr.transcribe("/tmp/b.mp4") == "hello world"
    assert loads["n"] == 1          # модель грузится один раз
    assert model.calls == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_transcribe.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.transcribe).

- [ ] **Step 3: Implement**

`tools/video/transcribe.py`:

```python
import asyncio
from typing import Protocol


class Transcriber(Protocol):
    async def transcribe(self, media_path: str) -> str: ...


class FasterWhisperTranscriber:
    def __init__(self, model_size: str = "base", concurrency: int = 1, model_loader=None) -> None:
        self._model_size = model_size
        self._sem = asyncio.Semaphore(concurrency)
        self._loader = model_loader or self._default_loader
        self._model = None

    def _default_loader(self):
        from faster_whisper import WhisperModel
        return WhisperModel(self._model_size)

    def _get_model(self):
        if self._model is None:
            self._model = self._loader()
        return self._model

    def _transcribe_sync(self, media_path: str) -> str:
        model = self._get_model()
        segments, _info = model.transcribe(media_path)
        return " ".join(seg.text.strip() for seg in segments).strip()

    async def transcribe(self, media_path: str) -> str:
        async with self._sem:
            return await asyncio.to_thread(self._transcribe_sync, media_path)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_transcribe.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/transcribe.py tests/test_video_transcribe.py
git commit -m "feat(video): local faster-whisper transcriber (injectable loader)"
```

---

### Task 9: Извлечение кадров (ffmpeg)

**Files:**
- Create: `tools/video/frames.py`
- Test: `tests/test_video_frames.py`

**Interfaces:**
- Produces: `tools.video.frames.extract_keyframes(media_path: str, n: int, runner=None) -> list[bytes]`. `runner(cmd: list[str])` исполняет ffmpeg (по умолчанию `subprocess.run`). Пустой/несуществующий media_path → `[]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_frames.py
import os
import tempfile
import pytest
from tools.video import frames


@pytest.mark.asyncio
async def test_extract_keyframes_reads_written_files():
    # реальный media-файл, чтобы пройти проверку существования
    fd, media = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)

    def fake_runner(cmd):
        # последний аргумент — паттерн вида .../frame_%03d.jpg
        pattern = cmd[-1]
        dirpath = os.path.dirname(pattern)
        for i in range(1, 3):
            with open(os.path.join(dirpath, f"frame_{i:03d}.jpg"), "wb") as f:
                f.write(b"JPG" + bytes([i]))

    try:
        out = await frames.extract_keyframes(media, n=2, runner=fake_runner)
        assert len(out) == 2
        assert out[0] == b"JPG\x01"
        assert out[1] == b"JPG\x02"
    finally:
        os.remove(media)


@pytest.mark.asyncio
async def test_extract_keyframes_missing_media_returns_empty():
    out = await frames.extract_keyframes("/no/such/file.mp4", n=4)
    assert out == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_frames.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.frames).

- [ ] **Step 3: Implement**

`tools/video/frames.py`:

```python
import asyncio
import os
import subprocess
import tempfile


def _default_run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


async def extract_keyframes(media_path: str, n: int, runner=None) -> list[bytes]:
    runner = runner or _default_run
    if not media_path or not os.path.exists(media_path):
        return []
    tmpdir = tempfile.mkdtemp()
    pattern = os.path.join(tmpdir, "frame_%03d.jpg")
    cmd = [
        "ffmpeg", "-i", media_path,
        "-vf", "thumbnail,scale=640:-1",
        "-frames:v", str(n), pattern,
    ]
    try:
        await asyncio.to_thread(runner, cmd)
        out: list[bytes] = []
        for name in sorted(os.listdir(tmpdir)):
            with open(os.path.join(tmpdir, name), "rb") as f:
                out.append(f.read())
        return out
    except Exception:
        return []
    finally:
        for name in os.listdir(tmpdir):
            try:
                os.remove(os.path.join(tmpdir, name))
            except OSError:
                pass
        try:
            os.rmdir(tmpdir)
        except OSError:
            pass
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_frames.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/frames.py tests/test_video_frames.py
git commit -m "feat(video): ffmpeg keyframe extraction (injectable runner)"
```

---

### Task 10: Vision-анализ кадров + роли в LLMClient

**Files:**
- Modify: `llm/client.py`
- Create: `tools/video/vision.py`
- Test: `tests/test_video_vision.py`, `tests/test_llm_roles.py`

**Interfaces:**
- Consumes: `LLMClient.complete(role, messages, tools=None)`.
- Produces:
  - `llm.client.Role` расширен `"vision"`, `"processor"`; `_model_for("vision")→model_vision`, `_model_for("processor")→model_processor`.
  - `tools.video.vision.analyze_frames(frames: list[bytes], llm) -> str`. Пустой список → `""` без вызова LLM.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_video_vision.py
import pytest
from tools.video import vision


class FakeLLM:
    def __init__(self):
        self.calls = []
    async def complete(self, role, messages, tools=None):
        self.calls.append((role, messages))
        return {"content": "видно человека и текст", "tool_calls": None}


@pytest.mark.asyncio
async def test_analyze_frames_empty_returns_blank_no_call():
    llm = FakeLLM()
    assert await vision.analyze_frames([], llm) == ""
    assert llm.calls == []


@pytest.mark.asyncio
async def test_analyze_frames_builds_image_message():
    llm = FakeLLM()
    out = await vision.analyze_frames([b"\x01\x02", b"\x03"], llm)
    assert out == "видно человека и текст"
    role, messages = llm.calls[0]
    assert role == "vision"
    user_content = messages[-1]["content"]
    image_blocks = [c for c in user_content if c.get("type") == "image_url"]
    assert len(image_blocks) == 2
    assert image_blocks[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
```

```python
# tests/test_llm_roles.py
from config.settings import Settings
from llm.client import LLMClient


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp")


def test_model_for_video_roles():
    c = LLMClient(_s())
    assert c._model_for("vision") == "mv"
    assert c._model_for("processor") == "mp"
    assert c._model_for("orchestrator") == "mo"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_vision.py tests/test_llm_roles.py -v`
Expected: FAIL (ModuleNotFoundError для vision; KeyError/ассерт для роли vision в `_model_for`).

- [ ] **Step 3: Extend LLMClient roles**

В `llm/client.py` заменить строку `Role = Literal["orchestrator", "assembler"]` на:

```python
Role = Literal["orchestrator", "assembler", "vision", "processor"]
```

и заменить тело `_model_for`:

```python
    def _model_for(self, role: Role) -> str:
        return {
            "orchestrator": self._settings.model_orchestrator,
            "assembler": self._settings.model_assembler,
            "vision": self._settings.model_vision,
            "processor": self._settings.model_processor,
        }[role]
```

- [ ] **Step 4: Implement vision.py**

`tools/video/vision.py`:

```python
import base64

_VISION_SYSTEM = (
    "Опиши, что происходит на кадрах видео: объекты, люди, текст-оверлеи, "
    "действия, общий визуальный стиль. Кратко, по делу."
)


def _data_url(jpeg: bytes) -> str:
    b64 = base64.b64encode(jpeg).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


async def analyze_frames(frames: list[bytes], llm) -> str:
    if not frames:
        return ""
    content = [{"type": "text", "text": "Опиши визуал этих кадров видео."}]
    for fr in frames:
        content.append({"type": "image_url", "image_url": {"url": _data_url(fr)}})
    messages = [
        {"role": "system", "content": _VISION_SYSTEM},
        {"role": "user", "content": content},
    ]
    msg = await llm.complete("vision", messages)
    return msg.get("content") or ""
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_vision.py tests/test_llm_roles.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add llm/client.py tools/video/vision.py tests/test_video_vision.py tests/test_llm_roles.py
git commit -m "feat(video): vision frame analysis and LLM vision/processor roles"
```

---

### Task 11: Конвейер обработки одного видео

**Files:**
- Create: `tools/video/processor.py`
- Test: `tests/test_video_processor.py`

**Interfaces:**
- Consumes: `core.models.VideoItem/VideoAnalysis`, `Settings`, `LLMClient.complete`, `Repository.cache_get_json/cache_put_json`, `Transcriber.transcribe`, `media.download_media`, `frames.extract_keyframes`, `vision.analyze_frames`.
- Produces: `tools.video.processor.process_video(item: VideoItem, settings, llm, repo, transcriber) -> VideoAnalysis`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_processor.py
import json
import pytest
from core.models import VideoItem, VideoAnalysis
from config.settings import Settings
from tools.video import processor


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp", vision_frames=2)


class FakeRepo:
    def __init__(self):
        self.store = {}
    async def cache_get_json(self, key, ttl, now=None):
        return self.store.get(key)
    async def cache_put_json(self, key, value, now=None):
        self.store[key] = value


class ProcLLM:
    """Возвращает JSON хуков/смыслов для роли processor."""
    def __init__(self):
        self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        return {"content": json.dumps({"hooks": ["хук1"], "meanings": "смысл"}), "tool_calls": None}


class BoomTranscriber:
    async def transcribe(self, media_path):
        raise AssertionError("не должен вызываться при наличии субтитров")


@pytest.mark.asyncio
async def test_process_video_uses_native_captions_and_caches():
    item = VideoItem(platform="youtube", video_id="abc", url="http://y/abc",
                     views=1500, captions_text="готовый транскрипт")
    repo = FakeRepo()
    llm = ProcLLM()
    analysis = await processor.process_video(item, _s(), llm, repo, BoomTranscriber())
    assert isinstance(analysis, VideoAnalysis)
    assert analysis.transcript == "готовый транскрипт"
    assert analysis.hooks == ["хук1"]
    assert analysis.meanings == "смысл"
    # закэшировано
    key = "video:youtube:abc"
    assert key in repo.store
    # повторный вызов берёт из кэша → processor LLM не вызывается снова
    calls_before = llm.calls
    again = await processor.process_video(item, _s(), llm, repo, BoomTranscriber())
    assert again.hooks == ["хук1"]
    assert llm.calls == calls_before
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_processor.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.processor).

- [ ] **Step 3: Implement**

`tools/video/processor.py`:

```python
import json
import os

from core.models import VideoAnalysis, VideoItem
from tools.video import frames as frames_mod
from tools.video import media as media_mod
from tools.video import vision as vision_mod

_PROC_SYSTEM = (
    "Ты — агент-обработчик видео. По транскрипту и визуальным заметкам выдели "
    "'хуки' (цепляющие приёмы и фразы) и основные смыслы. Верни строго JSON "
    '{"hooks": ["..."], "meanings": "..."} без пояснений.'
)


async def _synthesize(transcript: str, visual_notes: str, llm) -> tuple[list[str], str]:
    user = f"Транскрипт:\n{transcript}\n\nВизуал:\n{visual_notes}"
    msg = await llm.complete("processor", [
        {"role": "system", "content": _PROC_SYSTEM},
        {"role": "user", "content": user},
    ])
    raw = msg.get("content") or "{}"
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = {}
    hooks = data.get("hooks")
    meanings = data.get("meanings")
    return (
        hooks if isinstance(hooks, list) else [],
        meanings if isinstance(meanings, str) else raw,
    )


async def process_video(item: VideoItem, settings, llm, repo, transcriber) -> VideoAnalysis:
    key = f"video:{item.platform}:{item.video_id}"
    cached = await repo.cache_get_json(key, settings.cache_ttl)
    if cached is not None:
        return VideoAnalysis.model_validate(cached)

    media_path = None
    try:
        # транскрипт
        if item.captions_text:
            transcript = item.captions_text
        elif item.download_url:
            media_path = await media_mod.download_media(item.download_url)
            transcript = await transcriber.transcribe(media_path)
        else:
            transcript = ""
        # визуал (если есть медиа)
        if media_path is None and item.download_url:
            media_path = await media_mod.download_media(item.download_url)
        visual_notes = ""
        if media_path:
            frs = await frames_mod.extract_keyframes(media_path, settings.vision_frames)
            visual_notes = await vision_mod.analyze_frames(frs, llm)
        # синтез
        hooks, meanings = await _synthesize(transcript, visual_notes, llm)
        analysis = VideoAnalysis(
            platform=item.platform, video_id=item.video_id, url=item.url,
            views=item.views, transcript=transcript, visual_notes=visual_notes,
            hooks=hooks, meanings=meanings,
        )
    finally:
        if media_path:
            try:
                os.remove(media_path)
            except OSError:
                pass

    await repo.cache_put_json(key, analysis.model_dump())
    return analysis
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_processor.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/processor.py tests/test_video_processor.py
git commit -m "feat(video): single-video processing pipeline with caching"
```

---

### Task 12: Композитный инструмент analyze_videos

**Files:**
- Create: `tools/video/tool.py`
- Test: `tests/test_video_tool.py`

**Interfaces:**
- Consumes: `AdapterRegistry.resolve`, `processor.process_video`, `core.models.ToolResult`.
- Produces: `tools.video.tool.AnalyzeVideosTool(settings, llm, repo, adapter_registry, transcriber)` — атрибуты `name="analyze_videos"`, `description: str`, `parameters: dict`; `async run(query, platform=None, max_videos=None) -> ToolResult`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_tool.py
import json
import pytest
from core.models import VideoItem, ToolResult
from config.settings import Settings
from tools.video.adapters.registry import AdapterRegistry
from tools.video.tool import AnalyzeVideosTool


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp", max_videos_per_request=2, min_views=1000)


class FakeRepo:
    def __init__(self):
        self.store = {}
    async def cache_get_json(self, key, ttl, now=None):
        return self.store.get(key)
    async def cache_put_json(self, key, value, now=None):
        self.store[key] = value


class ProcLLM:
    async def complete(self, role, messages, tools=None):
        return {"content": json.dumps({"hooks": ["h"], "meanings": "m"}), "tool_calls": None}


class FakeAdapter:
    name = "youtube"
    provides_captions = True
    def __init__(self, items):
        self._items = items
    async def search(self, query, filters):
        return self._items


class BoomTranscriber:
    async def transcribe(self, media_path):
        raise AssertionError("captions present, transcriber unused")


@pytest.mark.asyncio
async def test_analyze_videos_returns_toolresult_top_n():
    items = [
        VideoItem(platform="youtube", video_id="a", url="http://y/a", views=3000, captions_text="ta"),
        VideoItem(platform="youtube", video_id="b", url="http://y/b", views=5000, captions_text="tb"),
        VideoItem(platform="youtube", video_id="c", url="http://y/c", views=500,  captions_text="tc"),
    ]
    reg = AdapterRegistry([FakeAdapter(items)])
    tool = AnalyzeVideosTool(_s(), ProcLLM(), FakeRepo(), reg, BoomTranscriber())
    res = await tool.run(query="topic")
    assert isinstance(res, ToolResult)
    assert res.source == "video"
    # min_views=1000 отсекает 'c'; max=2 → топ-2 по просмотрам: b(5000), a(3000)
    assert res.citations == ["http://y/b", "http://y/a"]
    assert "h" in res.content


@pytest.mark.asyncio
async def test_analyze_videos_no_results_degrades():
    reg = AdapterRegistry([FakeAdapter([])])
    tool = AnalyzeVideosTool(_s(), ProcLLM(), FakeRepo(), reg, BoomTranscriber())
    res = await tool.run(query="topic")
    assert res.source == "video"
    assert res.citations == []
    assert "не найдено" in res.content.lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_tool.py -v`
Expected: FAIL (ModuleNotFoundError: tools.video.tool).

- [ ] **Step 3: Implement**

`tools/video/tool.py`:

```python
import logging

from core.models import ToolResult
from tools.video.processor import process_video

logger = logging.getLogger(__name__)


def _render(analyses) -> str:
    blocks = []
    for a in analyses:
        hooks = "\n".join(f"- {h}" for h in a.hooks)
        blocks.append(
            f"### {a.platform} · {a.views} просмотров\n{a.url}\n\n"
            f"Хуки:\n{hooks}\n\nСмыслы: {a.meanings}\n\n"
            f"Транскрипт (фрагмент): {a.transcript[:500]}"
        )
    return "\n\n".join(blocks)


class AnalyzeVideosTool:
    name = "analyze_videos"
    description = (
        "Найти и разобрать видео из соцсетей (YouTube, TikTok): транскрипт, "
        "визуал, хуки и смыслы. Для запросов про видео, ролики, тренды, соцсети."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Тема для поиска видео"},
            "platform": {"type": "string", "enum": ["youtube", "tiktok"],
                         "description": "Платформа (опционально)"},
            "max_videos": {"type": "integer", "description": "Сколько видео разобрать (опционально)"},
        },
        "required": ["query"],
    }

    def __init__(self, settings, llm, repo, adapter_registry, transcriber) -> None:
        self._settings = settings
        self._llm = llm
        self._repo = repo
        self._adapters = adapter_registry
        self._transcriber = transcriber

    async def run(self, query: str, platform: str | None = None, max_videos: int | None = None) -> ToolResult:
        s = self._settings
        n = max_videos or s.max_videos_per_request
        adapters = self._adapters.resolve(platform)

        items = []
        for adapter in adapters:
            try:
                items.extend(await adapter.search(query, {"max_videos": n, "min_views": s.min_views}))
            except Exception as exc:  # noqa: BLE001 — деградация: пропускаем платформу
                logger.warning("adapter %s search failed: %s", getattr(adapter, "name", "?"), exc)

        items = [it for it in items if it.views >= s.min_views]
        items.sort(key=lambda it: it.views, reverse=True)
        items = items[:n]

        analyses = []
        for it in items:
            try:
                analyses.append(
                    await process_video(it, s, self._llm, self._repo, self._transcriber)
                )
            except Exception as exc:  # noqa: BLE001 — деградация: пропускаем видео
                logger.warning("process_video failed for %s: %s", it.url, exc)

        if not analyses:
            return ToolResult(source="video",
                              content="По запросу видео не найдено или не удалось разобрать.",
                              citations=[])
        return ToolResult(
            source="video",
            content=_render(analyses),
            citations=[a.url for a in analyses],
            meta={"count": len(analyses)},
        )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_tool.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tools/video/tool.py tests/test_video_tool.py
git commit -m "feat(video): composite analyze_videos tool"
```

---

### Task 13: Видео-интент и выбор таймаута в пайплайне

**Files:**
- Modify: `orchestrator/classifier.py`
- Modify: `bot/pipeline.py`
- Test: `tests/test_video_intent.py`

**Interfaces:**
- Produces: `orchestrator.classifier.looks_like_video_intent(query: str) -> bool`.
- Modifies: `bot.pipeline.handle_query` выбирает `video_request_timeout` при видео-интенте, иначе `request_timeout`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_video_intent.py
import asyncio
import pytest
from config.settings import Settings
from core.models import ResearchRequest, FinalReport
from orchestrator.classifier import looks_like_video_intent
from bot.pipeline import Deps, handle_query


def test_video_intent_detection():
    assert looks_like_video_intent("разбери видео про котов") is True
    assert looks_like_video_intent("что в тренде на TikTok") is True
    assert looks_like_video_intent("сколько весит Юпитер") is False


class SlowLLM:
    async def complete(self, role, messages, tools=None):
        await asyncio.sleep(0.05)
        return {"content": "x", "tool_calls": None}


class NoTools:
    def schemas(self):
        return []
    def get(self, name):
        raise KeyError(name)


class FakeRepo:
    async def get_cached(self, query, ttl, now=None):
        return None
    async def save(self, req, report, now=None):
        return None


def _deps():
    # request_timeout=0 (12-я позиция) → не-видео мгновенно ловит TimeoutError;
    # video_request_timeout=5 → видео-запрос успевает.
    s = Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4,
                 0, 30, 2, 180, 2, video_request_timeout=5)
    return Deps(settings=s, llm=SlowLLM(), registry=NoTools(), repo=FakeRepo())


@pytest.mark.asyncio
async def test_non_video_query_uses_short_timeout():
    req = ResearchRequest(user_id=1, chat_id=1, query="факт про Юпитер", level="L1")
    with pytest.raises(asyncio.TimeoutError):
        await handle_query(req, _deps())


@pytest.mark.asyncio
async def test_video_query_uses_long_timeout():
    req = ResearchRequest(user_id=1, chat_id=1, query="разбери видео про Юпитер", level="L1")
    report = await handle_query(req, _deps())
    assert isinstance(report, FinalReport)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_intent.py -v`
Expected: FAIL (ImportError: cannot import name 'looks_like_video_intent').

- [ ] **Step 3: Implement heuristic**

В `orchestrator/classifier.py` добавить в конец файла:

```python
_VIDEO_HINTS = (
    "видео", "ролик", "ролики", "tiktok", "тикток", "youtube", "ютуб",
    "shorts", "reels", "рилс", "рилз", "тренд", "соцсет", "клип",
)


def looks_like_video_intent(query: str) -> bool:
    q = query.lower()
    return any(hint in q for hint in _VIDEO_HINTS)
```

- [ ] **Step 4: Wire timeout selection in pipeline**

В `bot/pipeline.py` добавить импорт:

```python
from orchestrator.classifier import looks_like_video_intent
```

и в `handle_query` заменить последнюю строку

```python
    return await asyncio.wait_for(_work(), timeout=deps.settings.request_timeout)
```

на

```python
    timeout = (
        deps.settings.video_request_timeout
        if looks_like_video_intent(req.query)
        else deps.settings.request_timeout
    )
    return await asyncio.wait_for(_work(), timeout=timeout)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_video_intent.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add orchestrator/classifier.py bot/pipeline.py tests/test_video_intent.py
git commit -m "feat(video): video-intent heuristic and long timeout routing"
```

---

### Task 14: Проводка — регистрация инструмента, system-prompt, прогресс-сообщение

**Files:**
- Modify: `bot/main.py`
- Modify: `orchestrator/loop.py`
- Modify: `bot/handlers.py`
- Test: `tests/test_e2e_video_smoke.py`

**Interfaces:**
- Consumes: всё из Task 1–13.
- Produces: рабочая сборка: `analyze_videos` зарегистрирован в `ToolRegistry`; оркестратор знает о нём; на видео-интент handler шлёт прогресс-сообщение.

- [ ] **Step 1: Write the failing smoke test**

```python
# tests/test_e2e_video_smoke.py
import json
import pytest
from config.settings import Settings
from core.models import VideoItem, ToolResult
from tools.registry import ToolRegistry
from tools.video.adapters.registry import AdapterRegistry
from tools.video.tool import AnalyzeVideosTool
from orchestrator.loop import run_orchestration


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp", max_videos_per_request=2, min_views=0)


class FakeRepo:
    def __init__(self): self.store = {}
    async def cache_get_json(self, key, ttl, now=None): return self.store.get(key)
    async def cache_put_json(self, key, value, now=None): self.store[key] = value


class ScriptedLLM:
    """1) orchestrator зовёт analyze_videos; 2) processor отдаёт JSON; 3) финал."""
    def __init__(self): self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        if role == "processor":
            return {"content": json.dumps({"hooks": ["h"], "meanings": "m"}), "tool_calls": None}
        if role == "orchestrator" and self.calls == 1:
            return {"content": None, "tool_calls": [
                {"id": "1", "name": "analyze_videos", "arguments": json.dumps({"query": "котики"})}
            ]}
        return {"content": "готово", "tool_calls": None}


class FakeAdapter:
    name = "youtube"; provides_captions = True
    async def search(self, query, filters):
        return [VideoItem(platform="youtube", video_id="a", url="http://y/a",
                          views=10, captions_text="текст видео")]


class BoomTranscriber:
    async def transcribe(self, p): raise AssertionError("unused")


@pytest.mark.asyncio
async def test_orchestrator_invokes_video_tool():
    llm = ScriptedLLM()
    areg = AdapterRegistry([FakeAdapter()])
    tool = AnalyzeVideosTool(_s(), llm, FakeRepo(), areg, BoomTranscriber())
    registry = ToolRegistry([tool])
    results = await run_orchestration("разбери видео про котиков", "L2", llm, registry, _s())
    assert len(results) == 1
    assert isinstance(results[0], ToolResult)
    assert results[0].source == "video"
    assert results[0].citations == ["http://y/a"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `./.venv/Scripts/python.exe -m pytest tests/test_e2e_video_smoke.py -v`
Expected: FAIL — изначально из-за импорта/ничего, но цель: после Step 3–5 проходит. (Если падает на сборке — это и есть «красный».)

> Примечание: этот тест уже зелёный по коду Task 1–12 (loop generic). Он фиксирует, что оркестратор реально вызывает `analyze_videos`. Шаги 3–5 — проводка прод-сборки, которую тест напрямую не дёргает; их корректность подтверждается smoke-импортом в Step 6.

- [ ] **Step 3: Update orchestrator system prompt**

В `orchestrator/loop.py` в строковой константе `_SYSTEM` добавить предложение перед закрывающей скобкой:

```python
_SYSTEM = (
    "Ты — Агент-разведчик. Используй инструменты, идя от простого к сложному. "
    "Простой фактический вопрос → perplexity_search. Нужны первоисточники, статьи, "
    "PDF или несколько подвопросов → добавь firecrawl_scrape. "
    "Нужны видео, ролики, тренды или контент соцсетей → analyze_videos. "
    "Не вызывай лишних инструментов. Всегда сохраняй источники."
)
```

- [ ] **Step 4: Register the video tool in main.py**

В `bot/main.py` добавить импорты:

```python
from tools.video.apify_client import ApifyClient
from tools.video.adapters.youtube import YouTubeAdapter
from tools.video.adapters.tiktok import TikTokAdapter
from tools.video.adapters.registry import AdapterRegistry
from tools.video.transcribe import FasterWhisperTranscriber
from tools.video.tool import AnalyzeVideosTool
```

и заменить строку создания `registry`:

```python
    registry = ToolRegistry([PerplexityTool(settings), FirecrawlTool(settings)])
```

на сборку видео-инструмента и расширенный реестр:

```python
    apify = ApifyClient(settings.apify_token, timeout=settings.apify_timeout)
    adapters = AdapterRegistry([
        YouTubeAdapter(apify, settings.youtube_actor_id),
        TikTokAdapter(apify, settings.tiktok_actor_id),
    ])
    transcriber = FasterWhisperTranscriber(
        model_size=settings.whisper_model,
        concurrency=settings.whisper_concurrency,
    )
    llm = LLMClient(settings)
    video_tool = AnalyzeVideosTool(settings, llm, repo, adapters, transcriber)
    registry = ToolRegistry([
        PerplexityTool(settings),
        FirecrawlTool(settings),
        video_tool,
    ])
```

и ниже заменить создание `deps`, переиспользовав уже созданный `llm`:

```python
    deps = Deps(settings=settings, llm=llm, registry=registry, repo=repo)
```

(Удалить прежнюю строку `deps = Deps(..., llm=LLMClient(settings), ...)`.)

- [ ] **Step 5: Send progress message on video intent in handlers.py**

В `bot/handlers.py` добавить импорт:

```python
from orchestrator.classifier import classify, looks_like_video_intent
```

(заменив существующий `from orchestrator.classifier import classify`).

В `on_query`, сразу после `await message.bot.send_chat_action(message.chat.id, "typing")`, добавить:

```python
    if looks_like_video_intent(message.text):
        await message.answer("Собираю и разбираю видео — это займёт пару минут…")
```

- [ ] **Step 6: Run full suite and import smoke**

Run: `./.venv/Scripts/python.exe -m pytest -q`
Expected: все тесты проходят.

Run: `./.venv/Scripts/python.exe -c "import bot.main, bot.handlers, orchestrator.loop; print('wiring OK')"`
Expected: `wiring OK` (прод-сборка импортируется без ошибок).

- [ ] **Step 7: Commit**

```bash
git add bot/main.py orchestrator/loop.py bot/handlers.py tests/test_e2e_video_smoke.py
git commit -m "feat(video): wire analyze_videos into bot (registry, prompt, progress msg)"
```

---

## Deploy-блокеры (отложены — починить ДО боевого запуска связки 3)

1. **Apify-акторы:** сверить реальные `actor_id` и схемы входа/выхода YouTube- и TikTok-акторов с актуальной документацией Apify; поправить нормализацию полей в `adapters/youtube.py` и `adapters/tiktok.py` (имена `viewCount`, `subtitles`, `playCount`, `mediaUrls`, `webVideoUrl` и т.п. — гипотезы, проверить на живом ответе).
2. **ffmpeg:** убедиться, что `ffmpeg` установлен и в `PATH` на хосте (нужен для `extract_keyframes` и декода аудио в faster-whisper).
3. **faster-whisper:** `pip install faster-whisper`; первый запуск скачивает веса модели (`whisper_model`); прогреть/проверить время на целевом железе.
4. **Vision-модель:** проверить, что `model_vision` в OpenRouter реально vision-capable и принимает `image_url` data-URL через шлюз.
5. **Лимит sync-вызова Apify:** `run-sync-get-dataset-items` ограничен ~300с; при превышении (много/длинные видео) перейти на async-run актора + polling датасета.

## Follow-up (не блокирует)

- Дефолт `min_views` (идея упоминает «>1 млн») — настроить в `config.yaml` при наполнении.
- Стратегия выбора кадров: сейчас `thumbnail` + равномерно `n`; позже — scene-detection.
- Ограниченно-параллельная обработка нескольких видео (сейчас последовательно; тяжёлый семафор уже в транскрайбере).
