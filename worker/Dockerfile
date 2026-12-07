FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV TORCH_HOME=/models/torch \
    XDG_CACHE_HOME=/models/cache
RUN python -c "from demucs.pretrained import get_model; get_model('htdemucs')" \
 && python -c "import stable_whisper; stable_whisper.load_model('small')" \
 && find /models -type f
RUN pip install --no-cache-dir "psycopg[binary]"
COPY app.py .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]