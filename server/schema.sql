CREATE TABLE IF NOT EXISTS lyrics(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  artist TEXT NOT NULL DEFAULT '',
  title_norm TEXT NOT NULL,
  artist_norm TEXT NOT NULL DEFAULT '',
  lrc TEXT NOT NULL,
  lines INTEGER NOT NULL,
  hash TEXT NOT NULL UNIQUE,
  downloads INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lyrics_title ON lyrics(title_norm);
CREATE INDEX IF NOT EXISTS idx_lyrics_artist ON lyrics(artist_norm);
CREATE TABLE IF NOT EXISTS submissions(
  ip_hash TEXT NOT NULL,
  day TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(ip_hash, day)
);
