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
