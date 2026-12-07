import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

import pysubs2
import stable_whisper
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

SAMPLES, BG, OUT, FONTS = Path("/samples"), Path("/bg"), Path("/output"), Path("/fonts")
ALLOWED_FONTS = {"Bebas Neue", "Anton", "Playfair Display", "Space Mono"}
DEFAULT_FONT = "Bebas Neue"
MIN_CONF = float(os.getenv("MIN_CONF", "0.4"))

app = FastAPI()
model = stable_whisper.load_model("small")


class LineStyle(BaseModel):
    line: int
    font: str | None = None
    size: int | None = None
    color: str | None = None  # "#RRGGBB"


class RenderRequest(BaseModel):
    post_id: int
    audio_path: str
    vocals_path: str | None = None
    lyrics: str
    clip: str
    styles: list[LineStyle] = []


def resolve(base: Path, rel: str, what: str) -> Path:
    # blokuje ../ i ścieżki spoza katalogu bazowego
    p = (base / rel).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        raise HTTPException(404, detail={"error": f"{what}_not_found", "path": rel})
    return p


def separate_vocals(src: Path, out_dir: Path) -> Path:
    subprocess.run(
        [sys.executable, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs",
         "-o", str(out_dir), str(src)],
        check=True, capture_output=True, timeout=900)
    return out_dir / "htdemucs" / src.stem / "vocals.wav"

def align(path: Path, lyrics: str):
    lyrics = "\n".join(l.strip() for l in lyrics.replace("\r\n", "\n").split("\n") if l.strip())
    result = model.align(str(path), lyrics, language="en", original_split=True)
    lines = [s for s in result.segments if s.text.strip()]
    probs = [w.probability for s in lines for w in s.words if w.probability is not None]
    conf = sum(probs) / len(probs) if probs else None
    return lines, conf


def hex_to_color(value: str | None) -> pysubs2.Color:
    try:
        v = (value or "#FFFFFF").lstrip("#")
        return pysubs2.Color(int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))
    except (ValueError, IndexError):
        return pysubs2.Color(255, 255, 255)


def build_ass(lines, styles: list[LineStyle], out: Path) -> list[str]:
    by_line = {s.line: s for s in styles}
    used_fonts = []
    subs = pysubs2.SSAFile()
    subs.info.update({"PlayResX": "1080", "PlayResY": "1920", "WrapStyle": "0"})
    for i, seg in enumerate(lines):
        st = by_line.get(i, LineStyle(line=i))
        font = st.font if st.font in ALLOWED_FONTS else DEFAULT_FONT  # AI może zmyślić font
        size = min(max(st.size or 96, 48), 140)                       # AI może dać absurdalny rozmiar
        used_fonts.append(font)
        name = f"s{i}"
        subs.styles[name] = pysubs2.SSAStyle(
            fontname=font, fontsize=size, primarycolor=hex_to_color(st.color),
            outlinecolor=pysubs2.Color(0, 0, 0), outline=4, shadow=0,
            alignment=pysubs2.Alignment.MIDDLE_CENTER, marginl=80, marginr=80)
        subs.append(pysubs2.SSAEvent(
            start=int(seg.start * 1000), end=int(seg.end * 1000),
            text=seg.text.strip(), style=name))
    subs.save(str(out))
    return used_fonts


@app.get("/health")
def health():
    return {"ok": True, "ffmpeg": shutil.which("ffmpeg") is not None,
            "fonts": sorted(p.name for p in FONTS.glob("*.ttf"))}


@app.post("/render")
def render(req: RenderRequest):
    t0 = time.time()
    if not any(FONTS.glob("*.ttf")):
        raise HTTPException(500, detail={"error": "no_fonts"})

    audio = resolve(SAMPLES, req.audio_path, "audio")
    clip = resolve(BG, req.clip, "clip")
    tmp = Path(tempfile.mkdtemp())
    try:
        # źródło do wyrównania: twój stem > Demucs > miks
        if req.vocals_path:
            src, method = resolve(SAMPLES, req.vocals_path, "vocals"), "user_stem"
        else:
            try:
                src, method = separate_vocals(audio, tmp), "demucs"
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                src, method = audio, "mix"

        lines, conf = align(src, req.lyrics)
        if not lines or (conf is not None and conf < MIN_CONF):
            raise HTTPException(422, detail={
                "error": "alignment_low_confidence", "method": method, "confidence": conf})

        ass = tmp / "subs.ass"
        fonts_used = build_ass(lines, req.styles, ass)

        OUT.mkdir(exist_ok=True)
        out_file = OUT / f"post_{req.post_id}.mp4"
        try:
            subprocess.run([
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(clip), "-i", str(audio),
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                       f"ass={ass}:fontsdir={FONTS}",
                "-map", "0:v", "-map", "1:a", "-shortest", "-r", "30",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", str(out_file),
            ], check=True, capture_output=True, timeout=900)
        except subprocess.CalledProcessError as e:
            raise HTTPException(500, detail={"error": "render_failed",
                                              "stderr": e.stderr.decode(errors="ignore")[-500:]})
        except subprocess.TimeoutExpired:
            raise HTTPException(500, detail={"error": "render_timeout"})

        return {
            "file": out_file.name,
            "align_method": method,
            "align_confidence": round(conf, 3) if conf is not None else None,
            "lines": len(lines),
            "fonts_used": fonts_used,
            "render_s": round(time.time() - t0, 1),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@app.get("/output/{name}")
def get_output(name: str):
    return FileResponse(resolve(OUT, name, "output"), media_type="video/mp4", filename=name)