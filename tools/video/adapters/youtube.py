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
