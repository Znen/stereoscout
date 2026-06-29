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
