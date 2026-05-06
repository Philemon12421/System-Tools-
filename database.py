"""
database.py — Local SQLite database.
Zero cloud. Zero signup. Auto-creates pulse.db on first run.
"""
import sqlite3
from pathlib import Path

DB = Path(__file__).parent / "pulse.db"

def get_db():
    db = sqlite3.connect(str(DB))
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db

def init_db():
    db = get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS media (
        id             TEXT PRIMARY KEY,
        filename       TEXT NOT NULL,
        original_name  TEXT NOT NULL,
        media_type     TEXT NOT NULL,
        size           INTEGER DEFAULT 0,
        cloudinary_url TEXT,
        cloudinary_id  TEXT,
        uploaded_at    TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS posts (
        id            TEXT PRIMARY KEY,
        media_id      TEXT NOT NULL REFERENCES media(id),
        title         TEXT DEFAULT '',
        caption       TEXT NOT NULL,
        hashtags      TEXT DEFAULT '',
        platforms     TEXT NOT NULL,
        schedule_type TEXT NOT NULL,
        scheduled_at  TEXT,
        cron_expr     TEXT,
        status        TEXT DEFAULT 'pending',
        created_at    TEXT NOT NULL,
        published_at  TEXT,
        error_log     TEXT
    );

    CREATE TABLE IF NOT EXISTS accounts (
        id           TEXT PRIMARY KEY,
        platform     TEXT NOT NULL UNIQUE,
        display_name TEXT,
        token        TEXT,
        extra        TEXT DEFAULT '{}',
        linked_at    TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS pub_log (
        id         TEXT PRIMARY KEY,
        post_id    TEXT NOT NULL,
        platform   TEXT NOT NULL,
        status     TEXT NOT NULL,
        detail     TEXT,
        logged_at  TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS voice_projects (
        id           TEXT PRIMARY KEY,
        name         TEXT NOT NULL,
        media_id     TEXT REFERENCES media(id),
        script       TEXT,
        voice_id     TEXT,
        audio_file   TEXT,
        merged_file  TEXT,
        status       TEXT DEFAULT 'draft',
        created_at   TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS voice_clones (
        id           TEXT PRIMARY KEY,
        name         TEXT NOT NULL,
        description  TEXT,
        sample_file  TEXT NOT NULL,
        voice_rate   INTEGER DEFAULT 150,
        voice_volume REAL DEFAULT 1.0,
        created_at   TEXT NOT NULL
    );

    CREATE INDEX IF NOT EXISTS idx_posts_status ON posts(status);
    CREATE INDEX IF NOT EXISTS idx_posts_sched  ON posts(scheduled_at);
    """)
    db.commit()
    db.close()

init_db()
