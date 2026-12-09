"""Offline unit and Flask API integration tests for BTC Pulse Analytics."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.app import create_app
from src.db import get_connection, init_db, run_catalog_query, validate_readonly_sql
from src.guardrails import evaluate_marketing_guardrails
from src.indicators import build_technical_package, compute_ema, compute_fibonacci, compute_macd, compute_rsi
from src.scraper import parse_rss_xml
from src.sentiment import analyze_post


@pytest.fixture()
def seeded_db(tmp_path: Path) -> Path:
    """Create an isolated SQLite DB populated with realistic deterministic market + media fixtures."""
    db_path = tmp_path / "test_btc_pulse.db"
    init_db(db_path)

    base_dt = datetime(2026, 1, 1, tzinfo=timezone.utc)
    klines_rows = []
    fg_rows = []
    fr_rows = []

    price = 82000.0
    for day in range(240):
        dt = base_dt + timedelta(days=day)
        open_ms = int(dt.timestamp() * 1000)
        date_str = dt.strftime("%Y-%m-%d")
        delta = math.sin(day / 12.0) * 900.0 + (45.0 if day % 3 != 0 else -30.0)
        open_p = price
        close_p = max(40000.0, price + delta)
        high_p = max(open_p, close_p) + 650.0
        low_p = min(open_p, close_p) - 550.0
        vol = 18000.0 + (day % 10) * 1200.0
        for interval in ("1d", "4h", "1h"):
            klines_rows.append((interval, open_ms, date_str, open_p, high_p, low_p, close_p, vol, vol * close_p))
        fg_val = int(max(10, min(90, 50 + math.sin(day / 15.0) * 32)))
        fg_cls = "Extreme Greed" if fg_val >= 75 else "Extreme Fear" if fg_val <= 24 else "Neutral"
        fg_rows.append((int(dt.timestamp()), date_str, fg_val, fg_cls))
        fr_rows.append((open_ms, date_str, "BTCUSDT", 0.0001 + math.sin(day / 10.0) * 0.00025, close_p))
        price = close_p

    sample_posts = [
        ("p1", "BlockTempo", "台灣繁中媒體", "zh-TW", "比特幣突破關鍵壓力，ETF 淨流入創近期新高", "機構資金持續買進", "https://example.com/1", "2026-08-25T08:00:00Z", "2026-08-25", 0),
        ("p2", "ABMedia", "台灣繁中媒體", "zh-TW", "聯準會利率決議前夕，比特幣短線承壓回測", "通膨數據影響市場情緒", "https://example.com/2", "2026-08-25T10:00:00Z", "2026-08-25", 0),
        ("p3", "CoinDesk", "國際加密媒體", "en", "Bitcoin ETF inflows surge as BlackRock leads institutional rally", "Strong demand pushes BTC higher", "https://example.com/3", "2026-08-26T09:00:00Z", "2026-08-26", 0),
        ("p4", "Cointelegraph", "國際加密媒體", "en", "Crypto liquidations jump amid SEC lawsuit and regulatory crackdown", "Traders face volatility risk", "https://example.com/4", "2026-08-26T12:00:00Z", "2026-08-26", 0),
        ("p5", "HackerNews", "科技社群討論", "en", "Bitcoin Lightning protocol upgrade improves node security", "Discussion on Bitcoin scaling", "https://example.com/5", "2026-08-27T07:00:00Z", "2026-08-27", 142),
    ]

    media_rows = []
    for pid, src, grp, lang, title, summary, url, pub_at, pub_date, eng in sample_posts:
        nlp = analyze_post(title, summary)
        media_rows.append((
            pid, src, grp, lang, title, summary, url, pub_at, pub_date, eng,
            nlp["sentiment_score"], nlp["sentiment_label"], nlp["primary_topic"],
            nlp["matched_keywords"], "2026-08-28T00:00:00Z",
        ))

    with get_connection(db_path) as conn:
        conn.executemany(
            "INSERT INTO klines (interval, open_time, open_date, open, high, low, close, volume, quote_volume) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            klines_rows,
        )
        conn.executemany(
            "INSERT INTO fear_greed (timestamp_sec, record_date, value, classification) VALUES (?, ?, ?, ?)",
            fg_rows,
        )
        conn.executemany(
            "INSERT INTO funding_rates (funding_time, funding_date, symbol, funding_rate, mark_price) VALUES (?, ?, ?, ?, ?)",
            fr_rows,
        )
        conn.executemany(
            """
            INSERT INTO media_posts
            (post_id, source, channel_group, language, title, summary, url, published_at, published_date,
             engagement_score, sentiment_score, sentiment_label, primary_topic, matched_keywords, scraped_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            media_rows,
        )
        conn.commit()
    return db_path


def test_indicators_ema_macd_rsi_and_fib():
    closes = [100.0 + i * 0.5 for i in range(250)]
    ema200 = compute_ema(closes, 200)
    assert ema200[198] is None
    assert ema200[199] == pytest.approx(sum(closes[:200]) / 200, abs=0.05)
    assert ema200[-1] > ema200[199]

    macd = compute_macd(closes)
    assert macd["macd"][-1] is not None
    assert macd["signal"][-1] is not None

    rsi = compute_rsi(closes, 14)
    assert rsi[13] is None
    assert rsi[14] == 100.0

    candles = [
        {"open_time": i * 1000, "open_date": "2026-01-01", "open": c, "high": c + 2, "low": c - 2, "close": c, "volume": 100}
        for i, c in enumerate(closes)
    ]
    fib_auto = compute_fibonacci(candles, mode="auto", lookback=50)
    assert len(fib_auto["levels"]) == 7
    assert [lvl["ratio"] for lvl in fib_auto["levels"]] == [0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0]
    assert fib_auto["direction"] == "uptrend"

    fib_manual = compute_fibonacci(candles, mode="manual", manual_start=80000, manual_end=100000)
    assert fib_manual["levels"][3]["price"] == 90000.0

    with pytest.raises(ValueError):
        compute_fibonacci(candles, mode="manual", manual_start=90000, manual_end=90000)

    pkg = build_technical_package(candles)
    assert pkg["summary"]["ema200"] is not None


def test_bilingual_sentiment_and_topics():
    zh_bull = analyze_post("比特幣大漲突破歷史新高，貝萊德 ETF 單日淨流入創紀錄")
    assert zh_bull["sentiment_label"] == "bullish"
    assert zh_bull["sentiment_score"] > 0.3
    assert zh_bull["primary_topic"] == "ETF與機構資金"

    en_bear = analyze_post("Bitcoin plunges in massive liquidation crash after SEC lawsuit")
    assert en_bear["sentiment_label"] == "bearish"
    assert en_bear["sentiment_score"] < -0.3


def test_guardrails_green_and_red_and_validation():
    green = evaluate_marketing_guardrails(
        technical_summary={"rsi14": 52.0, "volatility_14_pct": 2.1, "fib_zone": "0.382 ~ 0.618 黃金分割區"},
        fear_greed_value=50,
        funding_rate_pct=0.008,
        tw_avg_sentiment=0.10,
        global_avg_sentiment=0.15,
        top_topic="ETF與機構資金",
    )
    assert green["overall_status"] == "green"
    assert green["red_count"] == 0

    red = evaluate_marketing_guardrails(
        technical_summary={"rsi14": 78.5, "volatility_14_pct": 6.2, "fib_zone": "突破 1.0 終點區間"},
        fear_greed_value=82,
        funding_rate_pct=0.045,
        tw_avg_sentiment=0.45,
        global_avg_sentiment=-0.10,
        top_topic="衍生品與市場波動",
    )
    assert red["overall_status"] == "red"
    assert red["red_count"] >= 3
    assert "強制警語" in red["marketing_playbook"]["compliance_disclaimer"]

    with pytest.raises(ValueError):
        evaluate_marketing_guardrails({}, 50, 0.01, 0.0, 0.0, thresholds={"rsi_oversold": 80, "rsi_overbought": 70})


def test_readonly_sql_validation_and_catalog(seeded_db: Path):
    assert validate_readonly_sql("SELECT COUNT(*) FROM media_posts;")
    with pytest.raises(ValueError):
        validate_readonly_sql("DROP TABLE media_posts;")
    with pytest.raises(ValueError):
        validate_readonly_sql("SELECT 1; DELETE FROM klines;")

    for qid in (
        "01_channel_sentiment_comparison",
        "02_topic_share_of_voice",
        "03_regime_performance_matrix",
        "04_daily_sentiment_vs_price",
    ):
        res = run_catalog_query(qid, db_path=seeded_db)
        assert res["row_count"] > 0
        assert res["execution_ms"] >= 0


def test_rss_xml_parser():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Bitcoin surges past resistance as ETF inflows grow</title>
        <link>https://example.com/btc-surge</link>
        <description>&lt;p&gt;Institutional buying rises sharply.&lt;/p&gt;</description>
        <pubDate>Wed, 09 Dec 2026 12:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    posts = parse_rss_xml(xml, {"source": "CoinDesk", "channel_group": "國際加密媒體", "language": "en"})
    assert len(posts) == 1
    assert posts[0]["sentiment_label"] == "bullish"
    assert posts[0]["primary_topic"] == "ETF與機構資金"


def test_flask_api_endpoints(seeded_db: Path):
    app = create_app(db_path=seeded_db)
    client = app.test_client()

    assert client.get("/api/health").get_json()["counts"]["media_posts"] == 5

    overview = client.get("/api/overview").get_json()
    assert overview["market_summary"]["latest_close"] > 0
    assert overview["guardrails"]["overall_status"] in ("green", "yellow", "red")

    market = client.get("/api/market?interval=4h&fib_mode=auto&fib_lookback=80").get_json()
    assert len(market["candles"]) == 240
    assert len(market["fibonacci"]["levels"]) == 7

    assert client.get("/api/market?interval=99m").status_code == 400

    sent = client.get("/api/sentiment?channel=台灣繁中媒體").get_json()
    assert sent["filtered_count"] == 2

    analytics = client.get("/api/analytics").get_json()
    assert len(analytics["regime_matrix"]) > 0
    assert len(analytics["correlations"]) >= 4

    eval_resp = client.post("/api/guardrails/evaluate", json={"rsi_overbought": 65, "rsi_oversold": 35})
    assert eval_resp.status_code == 200
    assert eval_resp.get_json()["thresholds"]["rsi_overbought"] == 65.0

    sql_list = client.get("/api/sql-queries").get_json()
    assert len(sql_list["queries"]) == 4

    sql_run = client.post("/api/sql-queries/run", json={"query_id": "02_topic_share_of_voice"})
    assert sql_run.status_code == 200
    assert sql_run.get_json()["row_count"] > 0

    sql_bad = client.post("/api/sql-queries/run", json={"sql": "DELETE FROM klines"})
    assert sql_bad.status_code == 400

    csv_posts = client.get("/api/export/posts.csv")
    assert csv_posts.status_code == 200
    assert "btc_media_sentiment_posts.csv" in csv_posts.headers["Content-Disposition"]

    csv_regime = client.get("/api/export/regime_summary.csv")
    assert csv_regime.status_code == 200
    assert "btc_regime_performance_matrix.csv" in csv_regime.headers["Content-Disposition"]
