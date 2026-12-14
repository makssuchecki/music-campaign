# Music Campaign Automation

Automated short-form video campaigns for independent musicians.
Give the system a song fragment and its lyrics: it picks a matching background clip, styles synced lyric subtitles with AI, renders a vertical video and publishes it as a YouTube Short.

## Problem

Releasing music means producing a steady stream of short vertical videos (Shorts / Reels / TikTok). For a solo artist, a lyric video for every fragment means hours of manual work: transcribing timings, choosing fonts, editing in a video editor, writing captions and hashtags. This system automates the whole chain and keeps a human in control of what gets published.

## How it works

```
Song ID ─▶ Get song ─▶ Create post ─▶ Pick clip ─▶ Style & caption (LLM) ─▶ Normalize style
                                                                                   │
   ┌───────────────────────────────────────────────────────────────────────────────┘
   ▼
Render (worker) ─▶ Render status ─┬─ ok ────────▶ Save result ─▶ Download clip ─▶ Upload to YouTube ─▶ Mark published
                                  ├─ alignment ─┐
                                  └─ other ─────┴▶ Mark failed ─▶ Notify failure (Telegram)
```

1. **Get song**: loads the song (title, artist, mood, lyrics, audio path) from PostgreSQL.
2. **Create post**: creates a campaign post with status `draft`.
3. **Pick clip**: selects a background clip whose mood overlaps with the song, preferring the least used.
4. **Style & caption**: Gemini assigns a font, size and colour to every lyric line and writes the caption and hashtags (structured JSON output, retries on failure).
5. **Normalize style**: validates the AI response (line indices, hashtags, caption length) and falls back to defaults if the LLM fails.
6. **Render**: the worker separates vocals (Demucs), aligns the lyrics to the audio (stable-ts / Whisper), builds ASS subtitles and renders a 1080×1920 video with ffmpeg.
7. **Render status**: routes by HTTP status: `200` success, `422` lyrics could not be aligned, anything else is an error.
8. **Save result / Upload / Mark published**: stores the result, uploads the video as a private YouTube Short and saves the video ID.
9. **Mark failed / Notify failure**: on error, marks the post as failed, logs the error and sends a Telegram notification.

## Architecture

| Component | Role |
|---|---|
| **n8n** | Orchestration, AI step, branching, error handling, publishing |
| **worker** (FastAPI, Python) | Vocal separation, lyric alignment, subtitle styling, video rendering |
| **PostgreSQL** | Songs, background clips, posts, post statistics, error log |
| **Gemini API** | Subtitle styling, captions, hashtags |
| **YouTube Data API** | Publishing |
| **Telegram Bot API** | Failure notifications |

### Data model

| Table | Contents |
|---|---|
| `songs` | Title, artist, lyrics, mood, BPM, release date, audio paths |
| `clips` | Background clips with mood tags, colour, motion, resolution, licence, usage count |
| `posts` | Every generated post: clip, alignment method and confidence, AI styles, caption, hashtags, status, YouTube ID, error |
| `post_stats` | Views / likes / comments over time |
| `workflow_errors` | Log of failed runs |

## Error handling and AI safeguards

- **Lyric alignment check**: the worker rejects alignments below a confidence threshold (`MIN_CONF`, default `0.4`) with `422`.
- **Fallback chain for vocals**: user-provided vocal stem → Demucs separation → full mix.
- **AI output validation**: structured output parser, font allow-list in the worker, `Normalize style` filters invalid lines and hashtags and clamps sizes.
- **Graceful degradation**: if the LLM fails after retries, the video is rendered with default styling instead of failing.
- **Retries**: `Style & caption`, `Render` and `Upload to YouTube` retry on failure.
- **Notifications**: failed posts are logged to `workflow_errors` and reported on Telegram.
- **Safe paths**: the worker only reads files inside its mounted folders.

## Setup

### Requirements

- Docker Desktop (on Windows with WSL2)
- Google AI Studio API key (Gemini, free tier)
- Google Cloud project with **YouTube Data API v3** enabled and an OAuth client (Web application)
- Telegram bot token from @BotFather

### 1. Clone and configure

```bash
git clone https://github.com/makssuchecki/music-campaign.git
cd music-campaign
```

Create `.env`:

```env
POSTGRES_USER=campaign
POSTGRES_PASSWORD=change_me
POSTGRES_DB=campaign
```

### 2. Add assets

```
fonts/    Bebas Neue, Anton, Playfair Display (static), Space Mono (.ttf from Google Fonts)
bg/       background clips (.mp4, vertical preferred) + tags.csv
samples/  song fragments (.wav) + songs.csv + lyrics/*.txt (one subtitle line per line)
```

`bg/tags.csv`

```csv
filename,mood,color,motion,source,license,crop_safe
wanderer.mp4,dark|melancholic|ethereal,green,slow,pexels,Pexels License,true
```

`samples/songs.csv`

```csv
title,artist,mood,bpm,release_date,audio_file,vocals_file,lyrics_file
Try to get it,maksino,dark,128,2026-12-07,trytoget-trim.wav,,lyrics/trytoget-trim.txt
```

`vocals_file` is optional. Leave it empty to let Demucs separate the vocals.

### 3. Start

```bash
docker compose up -d --build
docker compose exec worker python /scripts/ingest.py clips
docker compose exec worker python /scripts/ingest.py songs
```

The database schema (`db/init/01_schema.sql`) is applied automatically on the first start.

| Service | URL |
|---|---|
| n8n | http://localhost:5678 |
| worker | http://localhost:8001/health |
| PostgreSQL | localhost:5433 |

### 4. Import the workflow

1. In n8n: **Workflows → Import from File** → `n8n/workflow.json`.
2. Create credentials and select them in the nodes:
   - **Postgres**: host `postgres`, port `5432`, database / user / password from `.env`
   - **Google Gemini (PaLM) API**: AI Studio key
   - **YouTube OAuth2 API**: client ID and secret; redirect URI `http://localhost:5678/rest/oauth2-credential/callback`
   - **Telegram API**: bot token, then set your chat ID in `Notify failure`
3. Set the song in **Song ID** and run **Execute workflow**.

## Project structure

```
.
├── docker-compose.yml
├── db/init/01_schema.sql      database schema
├── worker/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app.py                 FastAPI: /health, /render, /output/{file}
├── scripts/ingest.py          imports songs and clips into PostgreSQL
├── n8n/workflow.json          exported n8n workflow
├── fonts/  bg/  samples/      assets (not committed)
└── output/                    rendered videos (not committed)
```

## Known limitations

- Rendering runs on CPU: about 1–3 minutes per 30–60 s fragment, longer with 4K background clips.
- Lyric alignment works best with English lyrics and a clean vocal stem; heavy reverb lowers confidence.
- Uploads from an unverified Google Cloud project are private, and OAuth tokens in testing mode expire after 7 days.
- On the Gemini free tier, prompts may be used by Google to improve its products.
