"""公開市場行情、恐慌指數與媒體 RSS 爬蟲（含雲端免 451 備援、平行抓取與防重複鎖）。"""

from __future__ import annotations

import email.utils
import hashlib
import html
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from src.db import get_connection, init_db
from src.sentiment import analyze_post, is_crypto_relevant

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) btc-pulse-analytics/2.0",
    "Accept": "application/json, application/xml, text/xml, */*",
}
TIMEOUT_SECONDS = 12

# Concurrency lock & cooldown state for web-triggered scrapes.
_SCRAPE_LOCK = threading.Lock()
_LAST_SCRAPE_MONOTONIC: float = 0.0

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

_OKX_BAR_MAP = {
    "1h": "1H",
    "4h": "4H",
    "1d": "1Dutc",
}


class ScrapeCooldownError(RuntimeError):
    """Raised when a web-triggered scrape hits the active cooldown window."""

    def __init__(self, remaining_seconds: int) -> None:
        self.remaining_seconds = remaining_seconds
        super().__init__(f"距離上次同步過近，請於 {remaining_seconds} 秒後再試。")


class ScrapeBusyError(RuntimeError):
    """Raised when another scrape is already running."""


def reset_scrape_cooldown() -> None:
    """Reset the in-memory scrape cooldown timer (primarily for tests)."""
    global _LAST_SCRAPE_MONOTONIC
    _LAST_SCRAPE_MONOTONIC = 0.0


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
    """Parse RFC 2822 / ISO 8601 dates to (ISO_UTC, YYYY-MM-DD), clamping future dates to now."""
    now = datetime.now(timezone.utc)
    if raw_date:
        text = raw_date.strip()
        for parser in ("rfc2822", "iso"):
            try:
                if parser == "rfc2822":
                    dt = email.utils.parsedate_to_datetime(text)
                else:
                    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                dt_utc = dt.astimezone(timezone.utc)
                if dt_utc > now:
                    dt_utc = now
                return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), dt_utc.strftime("%Y-%m-%d")
            except Exception:
                continue
    return now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%Y-%m-%d")


def _make_post_id(source: str, url: str) -> str:
    return hashlib.sha256(f"{source}::{url}".encode("utf-8")).hexdigest()[:24]


def _parse_binance_klines(raw_rows: list[Any], interval: str) -> list[dict[str, Any]]:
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


def _fetch_okx_klines(interval: str = "4h", limit: int = 300, max_seconds: float = 28.0) -> list[dict[str, Any]]:
    """Fallback public BTC-USDT spot candles from OKX (paginated with deadline, no API key required)."""
    bar = _OKX_BAR_MAP.get(interval, "4H")
    collected: dict[int, dict[str, Any]] = {}
    after: str | None = None
    pages = max(1, (limit + 99) // 100)
    deadline = time.monotonic() + max_seconds
    for page in range(pages):
        if time.monotonic() > deadline:
            break
        url = "https://www.okx.com/api/v5/market/candles" if page == 0 else "https://www.okx.com/api/v5/market/history-candles"
        params: dict[str, Any] = {"instId": "BTC-USDT", "bar": bar, "limit": 100}
        if after:
            params["after"] = after
        resp = requests.get(url, params=params, headers=REQUEST_HEADERS, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        data = resp.json().get("data", [])
        if not data:
            break
        for row in data:
            open_time = int(row[0])
            open_date = datetime.fromtimestamp(open_time / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
            collected[open_time] = {
                "interval": interval,
                "open_time": open_time,
                "open_date": open_date,
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
                "quote_volume": float(row[7]) if len(row) > 7 else float(row[5]) * float(row[4]),
            }
        after = str(min(int(r[0]) for r in data))
        if len(collected) >= limit:
            break
    ordered = [collected[k] for k in sorted(collected.keys())]
    return ordered[-limit:]


def fetch_binance_klines(interval: str = "4h", limit: int = 365) -> list[dict[str, Any]]:
    """Fetch BTCUSDT spot OHLCV candles, preferring US-cloud-safe data-api.binance.vision with fallbacks."""
    endpoints = (
        "https://data-api.binance.vision/api/v3/klines",
        "https://api.binance.com/api/v3/klines",
    )
    last_exc: Exception | None = None
    for url in endpoints:
        try:
            resp = requests.get(
                url,
                params={"symbol": "BTCUSDT", "interval": interval, "limit": limit},
                headers=REQUEST_HEADERS,
                timeout=TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            return _parse_binance_klines(resp.json(), interval)
        except Exception as exc:
            last_exc = exc

    try:
        rows = _fetch_okx_klines(interval=interval, limit=limit)
        if rows:
            return rows
    except Exception as okx_exc:
        last_exc = okx_exc

    raise RuntimeError(f"無法抓取 {interval} K 線（主備端點皆失敗）：{last_exc}")


def _fetch_okx_funding_rates(limit: int = 300, max_seconds: float = 28.0) -> list[dict[str, Any]]:
    """Fallback BTC-USDT-SWAP funding rate history from OKX public API (paginated with deadline, no HTTP 451)."""
    url = "https://www.okx.com/api/v5/public/funding-rate-history"
    collected: dict[int, dict[str, Any]] = {}
    after: str | None = None
    pages = max(1, (limit + 99) // 100)
    deadline = time.monotonic() + max_seconds
    for _ in range(pages):
        if time.monotonic() > deadline:
            break
        params: dict[str, Any] = {"instId": "BTC-USDT-SWAP", "limit": 100}
        if after:
            params["after"] = after
        resp = requests.get(url, params=params, headers=REQUEST_HEADERS, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        data = resp.json().get("data", [])
        if not data:
            break
        for item in data:
            ft = int(item["fundingTime"])
            fdate = datetime.fromtimestamp(ft / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
            rate_raw = item.get("realizedRate") or item.get("fundingRate")
            if rate_raw in (None, ""):
                continue
            collected[ft] = {
                "funding_time": ft,
                "funding_date": fdate,
                "symbol": "BTCUSDT",
                "funding_rate": float(rate_raw),
                "mark_price": None,
            }
        after = str(min(int(item["fundingTime"]) for item in data))
        if len(collected) >= limit:
            break
    ordered = [collected[k] for k in sorted(collected.keys())]
    return ordered[-limit:]


def fetch_binance_funding_rates(limit: int = 1000) -> list[dict[str, Any]]:
    """Fetch BTCUSDT perpetual funding rate history (1000x 8h ≈ 333d), falling back to OKX on 451/error."""
    url = "https://fapi.binance.com/fapi/v1/fundingRate"
    try:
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
        if rows:
            return rows
    except Exception:
        pass

    return _fetch_okx_funding_rates(limit=min(limit, 540))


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


def parse_rss_xml_with_stats(
    xml_text: str,
    feed_meta: dict[str, str],
    max_items: int = 30,
    filter_relevant: bool = True,
) -> tuple[list[dict[str, Any]], int]:
    """Parse RSS 2.0 or Atom XML into normalized media_posts records and return (posts, filtered_out_count)."""
    root = ET.fromstring(xml_text)
    now_iso = _utc_now_iso()
    posts: list[dict[str, Any]] = []
    filtered_out = 0

    items = root.findall(".//item")
    if not items:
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

        if filter_relevant and not is_crypto_relevant(title, summary):
            filtered_out += 1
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
    return posts, filtered_out


def parse_rss_xml(
    xml_text: str,
    feed_meta: dict[str, str],
    max_items: int = 30,
    filter_relevant: bool = True,
) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML into normalized media_posts records."""
    posts, _ = parse_rss_xml_with_stats(
        xml_text, feed_meta, max_items=max_items, filter_relevant=filter_relevant
    )
    return posts


def fetch_rss_feed(feed_meta: dict[str, str], max_items: int = 30) -> tuple[list[dict[str, Any]], int]:
    """Download and parse a single RSS media feed, returning (posts, filtered_out_count)."""
    resp = requests.get(feed_meta["url"], headers=REQUEST_HEADERS, timeout=TIMEOUT_SECONDS)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return parse_rss_xml_with_stats(resp.text, feed_meta, max_items=max_items, filter_relevant=True)


def fetch_hackernews_bitcoin(limit: int = 40) -> tuple[list[dict[str, Any]], int]:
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
    filtered_out = 0

    for hit in resp.json().get("hits", []):
        title = _strip_html(hit.get("title") or hit.get("story_title") or "")
        story_url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
        if not title:
            continue
        if not is_crypto_relevant(title):
            filtered_out += 1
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
    return posts, filtered_out


def get_configured_cooldown_seconds() -> int:
    """Read optional web-trigger scrape cooldown from SCRAPE_COOLDOWN_SECONDS."""
    raw = os.environ.get("SCRAPE_COOLDOWN_SECONDS", "").strip()
    if not raw:
        return 0
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


def run_full_scrape(
    db_path: str | Path | None = None,
    enforce_cooldown: bool = False,
    cooldown_seconds: int | None = None,
) -> dict[str, Any]:
    """Execute concurrent live ETL across all public sources and persist results into SQLite."""
    global _LAST_SCRAPE_MONOTONIC

    cd = get_configured_cooldown_seconds() if cooldown_seconds is None else max(0, int(cooldown_seconds))
    if not _SCRAPE_LOCK.acquire(blocking=False):
        raise ScrapeBusyError("目前已有爬蟲同步作業執行中，請稍候再試。")

    try:
        if enforce_cooldown and cd > 0 and _LAST_SCRAPE_MONOTONIC > 0:
            elapsed = time.monotonic() - _LAST_SCRAPE_MONOTONIC
            if elapsed < cd:
                raise ScrapeCooldownError(int(cd - elapsed) + 1)

        init_db(db_path)
        started_at = _utc_now_iso()
        results: dict[str, dict[str, Any]] = {}
        errors: list[str] = []
        total_filtered_out = 0

        # Fetch all external sources concurrently, then commit to SQLite in a single transaction.
        fetched: dict[str, Any] = {}
        tasks: dict[str, Any] = {
            "binance_klines_1d": lambda: fetch_binance_klines(interval="1d", limit=365),
            "binance_klines_4h": lambda: fetch_binance_klines(interval="4h", limit=300),
            "binance_klines_1h": lambda: fetch_binance_klines(interval="1h", limit=300),
            "binance_funding_rates": lambda: fetch_binance_funding_rates(limit=1000),
            "fear_greed": lambda: fetch_fear_greed(limit=180),
            "community_hackernews": lambda: fetch_hackernews_bitcoin(limit=40),
        }
        for feed in RSS_FEEDS:
            feed_copy = dict(feed)
            tasks[f"rss_{feed_copy['source'].lower()}"] = (lambda fm=feed_copy: fetch_rss_feed(fm, max_items=30))

        with ThreadPoolExecutor(max_workers=6) as pool:
            future_map = {pool.submit(fn): key for key, fn in tasks.items()}
            for fut in as_completed(future_map):
                key = future_map[fut]
                try:
                    fetched[key] = ("ok", fut.result())
                except Exception as exc:
                    fetched[key] = ("error", str(exc))

        with get_connection(db_path) as conn:
            # 1. Spot Klines
            for interval in ("1d", "4h", "1h"):
                key = f"binance_klines_{interval}"
                status_flag, data = fetched[key]
                if status_flag == "ok":
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO klines
                        (interval, open_time, open_date, open, high, low, close, volume, quote_volume)
                        VALUES (:interval, :open_time, :open_date, :open, :high, :low, :close, :volume, :quote_volume)
                        """,
                        data,
                    )
                    results[key] = {"status": "ok", "count": len(data)}
                else:
                    results[key] = {"status": "error", "error": data}
                    errors.append(f"{key}: {data}")

            # 2. Perpetual Funding Rates
            status_flag, data = fetched["binance_funding_rates"]
            if status_flag == "ok":
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO funding_rates
                    (funding_time, funding_date, symbol, funding_rate, mark_price)
                    VALUES (:funding_time, :funding_date, :symbol, :funding_rate, :mark_price)
                    """,
                    data,
                )
                results["binance_funding_rates"] = {"status": "ok", "count": len(data)}
            else:
                results["binance_funding_rates"] = {"status": "error", "error": data}
                errors.append(f"binance_funding_rates: {data}")

            # 3. Fear & Greed Index
            status_flag, data = fetched["fear_greed"]
            if status_flag == "ok":
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO fear_greed
                    (timestamp_sec, record_date, value, classification)
                    VALUES (:timestamp_sec, :record_date, :value, :classification)
                    """,
                    data,
                )
                results["fear_greed"] = {"status": "ok", "count": len(data)}
            else:
                results["fear_greed"] = {"status": "error", "error": data}
                errors.append(f"fear_greed: {data}")

            # 4. Media RSS Feeds + 5. Hacker News
            media_keys = [f"rss_{feed['source'].lower()}" for feed in RSS_FEEDS] + ["community_hackernews"]
            for key in media_keys:
                status_flag, data = fetched[key]
                if status_flag == "ok":
                    posts, filtered_out = data
                    total_filtered_out += filtered_out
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
                    results[key] = {"status": "ok", "count": len(posts), "filtered_out": filtered_out}
                else:
                    results[key] = {"status": "error", "error": data}
                    errors.append(f"{key}: {data}")

            finished_at = _utc_now_iso()
            ok_count = sum(1 for r in results.values() if r["status"] == "ok")
            status = "success" if not errors else ("partial" if ok_count > 0 else "failed")
            payload = {
                "started_at": started_at,
                "finished_at": finished_at,
                "status": status,
                "sources_ok": ok_count,
                "sources_total": len(results),
                "filtered_out_total": total_filtered_out,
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

        if ok_count > 0:
            _LAST_SCRAPE_MONOTONIC = time.monotonic()

        return payload
    finally:
        _SCRAPE_LOCK.release()


if __name__ == "__main__":
    summary = run_full_scrape()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
