-- utwory
CREATE TABLE IF NOT EXISTS songs (
  id            SERIAL PRIMARY KEY,
  title         TEXT NOT NULL,
  artist        TEXT NOT NULL,                 -- SAKRED / Wieża
  lyrics        TEXT NOT NULL,
  language      TEXT NOT NULL DEFAULT 'en',
  mood          TEXT[] NOT NULL,               -- {dark,melancholic}
  bpm           INT,
  release_date  DATE,
  audio_path    TEXT NOT NULL,                 -- samples/xyz.wav
  vocals_path   TEXT,                          -- opcjonalny suchy wokal
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (artist, title)
);

-- klipy tła
CREATE TABLE IF NOT EXISTS clips (
  id          SERIAL PRIMARY KEY,
  filename    TEXT UNIQUE NOT NULL,
  duration_s  REAL NOT NULL,
  width       INT NOT NULL,
  height      INT NOT NULL,
  mood        TEXT[] NOT NULL,
  color       TEXT,
  motion      TEXT CHECK (motion IN ('static','slow','fast')),
  crop_safe   BOOLEAN NOT NULL DEFAULT false,
  source      TEXT NOT NULL,                   -- own / pixabay / mixkit
  license     TEXT NOT NULL,
  times_used  INT NOT NULL DEFAULT 0,
  last_used   TIMESTAMPTZ
);

-- wygenerowane posty
CREATE TABLE IF NOT EXISTS posts (
  id                SERIAL PRIMARY KEY,
  song_id           INT NOT NULL REFERENCES songs(id),
  clip_id           INT REFERENCES clips(id),
  platform          TEXT NOT NULL DEFAULT 'youtube_shorts',
  status            TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft','pending_approval','approved','published','rejected','failed')),
  segment_start_s   REAL,                      -- który fragment utworu
  segment_end_s     REAL,
  caption           TEXT,
  hashtags          TEXT[],
  styles            JSONB,                     -- style linijek od LLM
  align_method      TEXT,                      -- user_stem / demucs / mix
  align_confidence  REAL,
  external_id       TEXT,                      -- ID filmu na YouTube
  error             TEXT,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  published_at      TIMESTAMPTZ
);

-- statystyki w czasie (szereg czasowy, rośnie z każdym pomiarem)
CREATE TABLE IF NOT EXISTS post_stats (
  id            SERIAL PRIMARY KEY,
  post_id       INT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  collected_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  views         INT NOT NULL,
  likes         INT NOT NULL,
  comments      INT NOT NULL
);

-- log błędów z n8n (Error Trigger), dane na slajd o wąskich gardłach
CREATE TABLE IF NOT EXISTS workflow_errors (
  id          SERIAL PRIMARY KEY,
  workflow    TEXT NOT NULL,
  node        TEXT,
  message     TEXT NOT NULL,
  post_id     INT REFERENCES posts(id),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_clips_mood ON clips USING GIN (mood);
CREATE INDEX IF NOT EXISTS idx_posts_song ON posts (song_id);
CREATE INDEX IF NOT EXISTS idx_post_stats_post ON post_stats (post_id, collected_at);