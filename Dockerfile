FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Предзагрузка модели faster-whisper в образ — детерминированный холодный старт
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('base')"

COPY . .

CMD ["python", "-m", "bot.main"]
