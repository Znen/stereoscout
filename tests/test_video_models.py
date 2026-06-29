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
