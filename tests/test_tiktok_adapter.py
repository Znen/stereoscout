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
