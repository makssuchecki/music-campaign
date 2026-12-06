import shutil
from fastapi import FastAPI

app = FastAPI()

@app.get("/health")
def health():
    import stable_whisper, demucs
    return {"ok": True, "ffmpeg": shutil.which("ffmpeg") is not None}