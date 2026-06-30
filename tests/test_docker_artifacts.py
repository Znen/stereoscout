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
