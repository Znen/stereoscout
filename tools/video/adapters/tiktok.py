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
