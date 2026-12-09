"""公開市場行情、恐慌指數與媒體 RSS 爬蟲。"""

from __future__ import annotations

import email.utils
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from src.db import get_connection, init_db
from src.sentiment import analyze_post, is_crypto_relevant

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) btc-pulse-analytics/1.0",
    "Accept": "application/json, application/xml, text/xml, */*",
}
TIMEOUT_SECONDS = 12

RSS_FEEDS: list[dict[str, str]] = [
    {
        "source": "BlockTempo",
        "channel_group": "台灣繁中媒體",
        "language": "zh-TW",
        "url": "https://www.blocktempo.com/feed/",
    },
    {
        "source": "ABMedia",
        "channel_group": "台灣繁中媒體",
        "language": "zh-TW",
        "url": "https://abmedia.io/feed",
    },
    {
        "source": "Blockcast",
        "channel_group": "台灣繁中媒體",
        "language": "zh-TW",
        "url": "https://blockcast.it/feed/",
    },
    {
        "source": "Cointelegraph",
        "channel_group": "國際加密媒體",
        "language": "en",
        "url": "https://cointelegraph.com/rss",
    },
    {
        "source": "Decrypt",
        "channel_group": "國際加密媒體",
        "language": "en",
        "url": "https://decrypt.co/feed",
    },
    {
        "source": "NewsBTC",
        "channel_group": "國際加密媒體",
        "language": "en",
        "url": "https://www.newsbtc.com/feed/",
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:400]


def _parse_pub_date(raw_date: str | None) -> tuple[str, str]:
    """Parse RFC 2822 / ISO 8601 dates to (ISO_UTC, YYYY-MM-DD)."""
    if raw_date:
        text = raw_date.strip()
        try:
            dt = email.utils.parsedate_to_datetime(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt_utc = dt.astimezone(timezone.utc)
            return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), dt_utc.strftime("%Y-%m-%d")
        except Exception:
            pass
        try:
            iso = text.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt_utc = dt.astimezone(timezone.utc)
            return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), dt_utc.strftime("%Y-%m-%d")
        except Exception:
            pass
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%Y-%m-%d")


def _make_post_id(source: str, url: str) -> str:
    return hashlib.sha256(f"{source}::{url}".encode("utf-8")).hexdigest()[:24]


def fetch_binance_klines(interval: str = "4h", limit: int = 365) -> list[dict[str, Any]]:
    """Fetch BTCUSDT spot OHLCV candles from Binance public API."""
    url = "https://api.binance.com/api/v3/klines"
    resp = requests.get(
        url,
        params={"symbol": "BTCUSDT", "interval": interval, "limit": limit},
        headers=REQUEST_HEADERS,
        timeout=TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    raw_rows = resp.json()
    candles: list[dict[str, Any]] = []
    for row in raw_rows:
        open_time = int(row[0])
        open_date = datetime.fromtimestamp(open_time / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
        candles.append({
            "interval": interval,
            "open_time": open_time,
            "open_date": open_date,
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
            "quote_volume": float(row[7]),
        })
    return candles


def fetch_binance_funding_rates(limit: int = 200) -> list[dict[str, Any]]:
    """Fetch BTCUSDT perpetual funding rate history from Binance public futures API."""
    url = "https://fapi.binance.com/fapi/v1/fundingRate"
    resp = requests.get(
        url,
        params={"symbol": "BTCUSDT", "limit": limit},
        headers=REQUEST_HEADERS,
        timeout=TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    rows: list[dict[str, Any]] = []
    for item in resp.json():
        ft = int(item["fundingTime"])
        fdate = datetime.fromtimestamp(ft / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
        mark_raw = item.get("markPrice")
        rows.append({
            "funding_time": ft,
            "funding_date": fdate,
            "symbol": item.get("symbol", "BTCUSDT"),
            "funding_rate": float(item["fundingRate"]),
            "mark_price": float(mark_raw) if mark_raw not in (None, "") else None,
        })
    return rows


def fetch_fear_greed(limit: int = 180) -> list[dict[str, Any]]:
    """Fetch historical daily Crypto Fear & Greed Index from Alternative.me."""
    url = "https://api.alternative.me/fng/"
    resp = requests.get(
        url,
        params={"limit": limit},
        headers=REQUEST_HEADERS,
        timeout=TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    payload = resp.json()
    rows: list[dict[str, Any]] = []
    for item in payload.get("data", []):
        ts = int(item["timestamp"])
        rdate = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        rows.append({
            "timestamp_sec": ts,
            "record_date": rdate,
            "value": int(item["value"]),
            "classification": str(item.get("value_classification", "Neutral")),
        })
    return rows


def parse_rss_xml(xml_text: str, feed_meta: dict[str, str], max_items: int = 30) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML into normalized media_posts records."""
    root = ET.fromstring(xml_text)
    now_iso = _utc_now_iso()
    posts: list[dict[str, Any]] = []

    items = root.findall(".//item")
    if not items:
        # Atom fallback
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        items = root.findall(".//atom:entry", ns)

    for item in items[:max_items]:
        title_el = item.find("title")
        link_el = item.find("link")
        desc_el = item.find("description")
        if desc_el is None:
            desc_el = item.find("{http://purl.org/rss/1.0/modules/content/}encoded")
        pub_el = item.find("pubDate")
        if pub_el is None:
            pub_el = item.find("{http://purl.org/dc/elements/1.1/}date")

        title = _strip_html(title_el.text if title_el is not None else "")
        link = (link_el.text or "").strip() if link_el is not None else ""
        if not link and link_el is not None:
            link = (link_el.attrib.get("href") or "").strip()
        summary = _strip_html(desc_el.text if desc_el is not None else "")
        if not title or not link:
            continue

        pub_at, pub_date = _parse_pub_date(pub_el.text if pub_el is not None else None)
        nlp = analyze_post(title, summary)
        posts.append({
            "post_id": _make_post_id(feed_meta["source"], link),
            "source": feed_meta["source"],
            "channel_group": feed_meta["channel_group"],
            "language": feed_meta["language"],
            "title": title,
            "summary": summary,
            "url": link,
            "published_at": pub_at,
            "published_date": pub_date,
            "engagement_score": 0,
            "sentiment_score": nlp["sentiment_score"],
            "sentiment_label": nlp["sentiment_label"],
            "primary_topic": nlp["primary_topic"],
            "matched_keywords": nlp["matched_keywords"],
            "scraped_at": now_iso,
        })
    return posts


def fetch_rss_feed(feed_meta: dict[str, str], max_items: int = 30) -> list[dict[str, Any]]:
    """Download and parse a single RSS media feed."""
    resp = requests.get(feed_meta["url"], headers=REQUEST_HEADERS, timeout=TIMEOUT_SECONDS)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return parse_rss_xml(resp.text, feed_meta, max_items=max_items)


def fetch_hackernews_bitcoin(limit: int = 40) -> list[dict[str, Any]]:
    """Fetch recent Bitcoin community discussions from Hacker News Algolia public API."""
    url = "https://hn.algolia.com/api/v1/search_by_date"
    resp = requests.get(
        url,
        params={"query": "bitcoin", "tags": "story", "hitsPerPage": limit},
        headers=REQUEST_HEADERS,
        timeout=TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    now_iso = _utc_now_iso()
    posts: list[dict[str, Any]] = []

    for hit in resp.json().get("hits", []):
        title = _strip_html(hit.get("title") or hit.get("story_title") or "")
        story_url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
        if not title or not is_crypto_relevant(title):
            continue
        pub_at, pub_date = _parse_pub_date(hit.get("created_at"))
        points = int(hit.get("points") or 0)
        comments = int(hit.get("num_comments") or 0)
        summary = f"Hacker News 社群討論｜熱度 {points} points、{comments} 則留言"
        nlp = analyze_post(title, "")
        posts.append({
            "post_id": _make_post_id("HackerNews", story_url),
            "source": "HackerNews",
            "channel_group": "科技社群討論",
            "language": "en",
            "title": title,
            "summary": summary,
            "url": story_url,
            "published_at": pub_at,
            "published_date": pub_date,
            "engagement_score": points + comments,
            "sentiment_score": nlp["sentiment_score"],
            "sentiment_label": nlp["sentiment_label"],
            "primary_topic": nlp["primary_topic"],
            "matched_keywords": nlp["matched_keywords"],
            "scraped_at": now_iso,
        })
    return posts


def run_full_scrape(db_path: str | Path | None = None) -> dict[str, Any]:
    """Execute full live ETL across all public sources and persist results into SQLite."""
    init_db(db_path)
    started_at = _utc_now_iso()
    results: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    with get_connection(db_path) as conn:
        # 1. Binance Spot Klines across 1h, 4h, 1d
        for interval, limit in (("1d", 365), ("4h", 300), ("1h", 300)):
            key = f"binance_klines_{interval}"
            try:
                rows = fetch_binance_klines(interval=interval, limit=limit)
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO klines
                    (interval, open_time, open_date, open, high, low, close, volume, quote_volume)
                    VALUES (:interval, :open_time, :open_date, :open, :high, :low, :close, :volume, :quote_volume)
                    """,
                    rows,
                )
                results[key] = {"status": "ok", "count": len(rows)}
            except Exception as exc:
                results[key] = {"status": "error", "error": str(exc)}
                errors.append(f"{key}: {exc}")

        # 2. Binance Futures Funding Rates
        try:
            funding_rows = fetch_binance_funding_rates(limit=200)
            conn.executemany(
                """
                INSERT OR REPLACE INTO funding_rates
                (funding_time, funding_date, symbol, funding_rate, mark_price)
                VALUES (:funding_time, :funding_date, :symbol, :funding_rate, :mark_price)
                """,
                funding_rows,
            )
            results["binance_funding_rates"] = {"status": "ok", "count": len(funding_rows)}
        except Exception as exc:
            results["binance_funding_rates"] = {"status": "error", "error": str(exc)}
            errors.append(f"binance_funding_rates: {exc}")

        # 3. Alternative.me Fear & Greed Index
        try:
            fg_rows = fetch_fear_greed(limit=180)
            conn.executemany(
                """
                INSERT OR REPLACE INTO fear_greed
                (timestamp_sec, record_date, value, classification)
                VALUES (:timestamp_sec, :record_date, :value, :classification)
                """,
                fg_rows,
            )
            results["fear_greed"] = {"status": "ok", "count": len(fg_rows)}
        except Exception as exc:
            results["fear_greed"] = {"status": "error", "error": str(exc)}
            errors.append(f"fear_greed: {exc}")

        # 4. Media RSS Feeds (TW + Global)
        for feed in RSS_FEEDS:
            key = f"rss_{feed['source'].lower()}"
            try:
                posts = fetch_rss_feed(feed, max_items=30)
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO media_posts
                    (post_id, source, channel_group, language, title, summary, url,
                     published_at, published_date, engagement_score, sentiment_score,
                     sentiment_label, primary_topic, matched_keywords, scraped_at)
                    VALUES (:post_id, :source, :channel_group, :language, :title, :summary, :url,
                            :published_at, :published_date, :engagement_score, :sentiment_score,
                            :sentiment_label, :primary_topic, :matched_keywords, :scraped_at)
                    """,
                    posts,
                )
                results[key] = {"status": "ok", "count": len(posts)}
            except Exception as exc:
                results[key] = {"status": "error", "error": str(exc)}
                errors.append(f"{key}: {exc}")

        # 5. Hacker News Community Discussions
        try:
            hn_posts = fetch_hackernews_bitcoin(limit=40)
            conn.executemany(
                """
                INSERT OR REPLACE INTO media_posts
                (post_id, source, channel_group, language, title, summary, url,
                 published_at, published_date, engagement_score, sentiment_score,
                 sentiment_label, primary_topic, matched_keywords, scraped_at)
                VALUES (:post_id, :source, :channel_group, :language, :title, :summary, :url,
                        :published_at, :published_date, :engagement_score, :sentiment_score,
                        :sentiment_label, :primary_topic, :matched_keywords, :scraped_at)
                """,
                hn_posts,
            )
            results["community_hackernews"] = {"status": "ok", "count": len(hn_posts)}
        except Exception as exc:
            results["community_hackernews"] = {"status": "error", "error": str(exc)}
            errors.append(f"community_hackernews: {exc}")

        finished_at = _utc_now_iso()
        ok_count = sum(1 for r in results.values() if r["status"] == "ok")
        status = "success" if not errors else ("partial" if ok_count > 0 else "failed")
        payload = {
            "started_at": started_at,
            "finished_at": finished_at,
            "status": status,
            "sources_ok": ok_count,
            "sources_total": len(results),
            "details": results,
            "errors": errors,
        }
        conn.execute(
            """
            INSERT INTO scrape_runs (started_at, finished_at, status, summary_json)
            VALUES (?, ?, ?, ?)
            """,
            (started_at, finished_at, status, json.dumps(payload, ensure_ascii=False)),
        )
        conn.commit()

    return payload


if __name__ == "__main__":
    summary = run_full_scrape()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
