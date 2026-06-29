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
