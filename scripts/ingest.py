"""Import danych do bazy. Użycie: python /scripts/ingest.py clips|songs"""
import csv, json, os, subprocess, sys
from pathlib import Path
import psycopg

DB = os.environ["DATABASE_URL"]
BG = Path("/bg")
SAMPLES = Path("/samples")


def read_csv(path: Path):
    # utf-8-sig zjada BOM; sniffer łapie ";" z polskiego Excela
    text = path.read_text(encoding="utf-8-sig")
    dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;")
    return list(csv.DictReader(text.splitlines(), dialect=dialect))


def truthy(v) -> bool:
    return str(v or "").strip().lower() in {"1", "true", "yes", "tak"}


def moods(v) -> list[str]:
    return [m.strip().lower() for m in (v or "").split("|") if m.strip()]


def probe(path: Path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    s = d["streams"][0]
    return float(d["format"]["duration"]), int(s["width"]), int(s["height"])


def ingest_clips(conn):
    ok = skipped = 0
    for row in read_csv(BG / "tags.csv"):
        path = BG / row["filename"].strip()
        if not path.exists():
            print(f"SKIP brak pliku: {path}")
            skipped += 1
            continue
        try:
            dur, w, h = probe(path)
        except (subprocess.CalledProcessError, KeyError, IndexError):
            print(f"SKIP ffprobe nie odczytał: {path}")
            skipped += 1
            continue
        conn.execute(
            """INSERT INTO clips (filename, duration_s, width, height, mood, color, motion,
                                  crop_safe, source, license)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (filename) DO UPDATE SET
                 duration_s=EXCLUDED.duration_s, width=EXCLUDED.width, height=EXCLUDED.height,
                 mood=EXCLUDED.mood, color=EXCLUDED.color, motion=EXCLUDED.motion,
                 crop_safe=EXCLUDED.crop_safe, source=EXCLUDED.source, license=EXCLUDED.license""",
            (path.name, dur, w, h, moods(row["mood"]), row.get("color") or None,
             row.get("motion") or None, truthy(row.get("crop_safe")),
             row["source"], row["license"]))
        ok += 1
    print(f"clips: {ok} OK, {skipped} pominiętych")


def ingest_songs(conn):
    ok = skipped = 0
    for row in read_csv(SAMPLES / "songs.csv"):
        audio = SAMPLES / row["audio_file"].strip()
        lyrics_file = SAMPLES / row["lyrics_file"].strip()
        if not audio.exists() or not lyrics_file.exists():
            print(f"SKIP brak audio lub tekstu: {row['title']}")
            skipped += 1
            continue
        vocals = (row.get("vocals_file") or "").strip() or None
        if vocals and not (SAMPLES / vocals).exists():
            print(f"WARN brak wokalu {vocals}, zapisuję bez niego")
            vocals = None
        conn.execute(
            """INSERT INTO songs (title, artist, lyrics, mood, bpm, release_date,
                                  audio_path, vocals_path)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (artist, title) DO UPDATE SET
                 lyrics=EXCLUDED.lyrics, mood=EXCLUDED.mood, bpm=EXCLUDED.bpm,
                 release_date=EXCLUDED.release_date, audio_path=EXCLUDED.audio_path,
                 vocals_path=EXCLUDED.vocals_path""",
            (row["title"].strip(), row["artist"].strip(),
             lyrics_file.read_text(encoding="utf-8-sig").strip(),
             moods(row["mood"]), int(row["bpm"]) if row.get("bpm") else None,
             row.get("release_date") or None, audio.name if audio.parent == SAMPLES else row["audio_file"].strip(),
             vocals))
        ok += 1
    print(f"songs: {ok} OK, {skipped} pominiętych")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else ""
    jobs = {"clips": ingest_clips, "songs": ingest_songs}
    if target not in jobs:
        sys.exit("Użycie: python /scripts/ingest.py clips|songs")
    with psycopg.connect(DB) as conn:
        jobs[target](conn)