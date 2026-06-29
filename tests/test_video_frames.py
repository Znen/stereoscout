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
