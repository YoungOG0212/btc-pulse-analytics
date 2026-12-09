-- SQLite schema for btc_pulse.db

CREATE TABLE IF NOT EXISTS klines (
    interval TEXT NOT NULL,
    open_time INTEGER NOT NULL,
    open_date TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    quote_volume REAL DEFAULT 0,
    PRIMARY KEY (interval, open_time)
);

CREATE INDEX IF NOT EXISTS idx_klines_interval_date ON klines(interval, open_date);

CREATE TABLE IF NOT EXISTS funding_rates (
    funding_time INTEGER PRIMARY KEY,
    funding_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    funding_rate REAL NOT NULL,
    mark_price REAL
);

CREATE INDEX IF NOT EXISTS idx_funding_date ON funding_rates(funding_date);

CREATE TABLE IF NOT EXISTS fear_greed (
    timestamp_sec INTEGER PRIMARY KEY,
    record_date TEXT NOT NULL UNIQUE,
    value INTEGER NOT NULL,
    classification TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_posts (
    post_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    channel_group TEXT NOT NULL,
    language TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT DEFAULT '',
    url TEXT NOT NULL,
    published_at TEXT NOT NULL,
    published_date TEXT NOT NULL,
    engagement_score INTEGER DEFAULT 0,
    sentiment_score REAL NOT NULL,
    sentiment_label TEXT NOT NULL,
    primary_topic TEXT NOT NULL,
    matched_keywords TEXT DEFAULT '',
    scraped_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_media_posts_date ON media_posts(published_date);
CREATE INDEX IF NOT EXISTS idx_media_posts_channel ON media_posts(channel_group, source);
CREATE INDEX IF NOT EXISTS idx_media_posts_topic ON media_posts(primary_topic);

CREATE TABLE IF NOT EXISTS scrape_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    status TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
