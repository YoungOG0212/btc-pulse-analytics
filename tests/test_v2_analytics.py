"""Comprehensive offline unit and Flask API tests for BTC Pulse Analytics v2 upgrades."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from src.analytics import (
    MIN_CORR_SAMPLES,
    _apply_holm_bonferroni,
    _safe_correlation,
    get_analytics_payload,
    get_guardrails_payload,
)
from src.app import create_app
from src.db import get_connection, init_db, run_catalog_query, run_readonly_sql
from src.guardrails import backtest_guardrails, evaluate_marketing_guardrails
from src.scraper import (
    ScrapeCooldownError,
    parse_rss_xml_with_stats,
    reset_scrape_cooldown,
    run_full_scrape,
)
from src.sentiment import DEFAULT_TOPIC, analyze_post, is_crypto_relevant
from src.sentiment_eval import evaluate_golden_set


def _seed_v2_db(db_path: Path, days: int = 80, include_unclosed_today: bool = False) -> Path:
    """Create an isolated SQLite DB with closed daily candles, F&G, funding rates, and media posts."""
    init_db(db_path)
    end_closed = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=2)
    start_dt = end_closed - timedelta(days=days - 1)

    klines_rows = []
    fg_rows = []
    fr_rows = []
    price = 62000.0

    for i in range(days):
        dt = start_dt + timedelta(days=i)
        open_ms = int(dt.timestamp() * 1000)
        date_str = dt.strftime("%Y-%m-%d")
        # Create alternating calm and high-volatility regimes for realistic backtest splits
        shock = 3200.0 if (i % 15 in (0, 1, 2)) else 450.0
        delta = math.sin(i / 4.0) * shock
        open_p = price
        close_p = max(30000.0, price + delta)
        high_p = max(open_p, close_p) + (1800.0 if shock > 1000 else 400.0)
        low_p = min(open_p, close_p) - (1700.0 if shock > 1000 else 350.0)
        vol = 15000.0 + (i % 7) * 1500.0
        for interval in ("1d", "4h", "1h"):
            klines_rows.append((interval, open_ms, date_str, open_p, high_p, low_p, close_p, vol, vol * close_p))

        if i % 15 in (0, 1, 2):
            fg_val = 15
            fg_cls = "Extreme Fear"
            fr_val = 0.00045
        elif i == days - 1:
            fg_val = 82
            fg_cls = "Extreme Greed"
            fr_val = 0.00010
        else:
            fg_val = 50 + int(math.sin(i / 6.0) * 15)
            fg_cls = "Neutral"
            fr_val = 0.00008
        fg_rows.append((int(dt.timestamp()), date_str, fg_val, fg_cls))
        fr_rows.append((open_ms, date_str, "BTCUSDT", fr_val, close_p))
        price = close_p

    if include_unclosed_today:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        klines_rows.append(("1d", now_ms, today_str, price, price + 100, price - 100, price + 50, 500.0, 500.0 * price))
        fg_rows.append((int(datetime.now(timezone.utc).timestamp()), today_str, 88, "Extreme Greed"))

    latest_date = end_closed.strftime("%Y-%m-%d")
    old_date = (end_closed - timedelta(days=20)).strftime("%Y-%m-%d")
    # TW: 2 macro + 2 tech (50% / 50%); Global: 2 macro + 10 tech (16.7% / 83.3%) + 1 stale old post
    media_specs = [
        ("old1", "BlockTempo", "台灣繁中媒體", "zh-TW", "舊聞比特幣大漲", old_date, "價格走勢與市場情緒", 0.6, "bullish"),
        ("tw1", "BlockTempo", "台灣繁中媒體", "zh-TW", "聯準會升息點陣圖偏鷹", latest_date, "總經與利率政策", -0.5, "bearish"),
        ("tw2", "ABMedia", "台灣繁中媒體", "zh-TW", "鮑爾談利率與通膨政策", latest_date, "總經與利率政策", -0.2, "bearish"),
        ("tw3", "Blockcast", "台灣繁中媒體", "zh-TW", "比特幣閃電網路升級", latest_date, "技術與鏈上生態", 0.3, "bullish"),
        ("tw4", "Blockcast", "台灣繁中媒體", "zh-TW", "以太坊抗量子協議測試網", latest_date, "技術與鏈上生態", 0.1, "neutral"),
        ("gl1", "Cointelegraph", "國際加密媒體", "en", "Fed rate decision update", latest_date, "總經與利率政策", -0.3, "bearish"),
        ("gl2", "Decrypt", "國際加密媒體", "en", "FOMC policy outlook for BTC", latest_date, "總經與利率政策", -0.1, "neutral"),
    ]
    for idx in range(10):
        media_specs.append((
            f"gl_tech_{idx}", "Cointelegraph", "國際加密媒體", "en",
            f"Bitcoin protocol security update #{idx}", latest_date, "技術與鏈上生態", 0.15, "bullish",
        ))

    media_rows = [
        (
            pid, src, grp, lang, title, "", f"https://example.com/{pid}",
            f"{pdate}T10:00:00Z", pdate, 0, score, lbl, topic, "", f"{latest_date}T12:00:00Z",
        )
        for pid, src, grp, lang, title, pdate, topic, score, lbl in media_specs
    ]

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


def test_relevance_filter_and_default_topic():
    assert is_crypto_relevant("Apple 全球服務大當機！App Store 一度癱瘓") is False
    assert is_crypto_relevant("Anthropic 替 Claude 加上 Explore 頁面") is False
    assert is_crypto_relevant("Spotify lays off 400 employees globally") is False

    assert is_crypto_relevant("Bitcoin reclaims $50K ahead of FOMC decision") is True
    assert is_crypto_relevant("聯準會點陣圖偏鷹，市場聚焦升息路徑") is True
    assert is_crypto_relevant("SEC proposes broker-dealer overhaul for digital assets") is True

    assert DEFAULT_TOPIC == "其他幣圈動態"
    generic = analyze_post("Major exchange opens regional office in Taipei", "Team hiring locally.")
    assert generic["primary_topic"] == DEFAULT_TOPIC


def test_negation_clause_bounds_and_word_boundaries():
    assert analyze_post("Bitcoin shrugs off regulatory fears to rebound above $68K")["sentiment_label"] == "bullish"
    assert analyze_post("無懼聯準會鷹派訊號，比特幣強勢反彈重回六萬八千美元")["sentiment_label"] == "bullish"
    assert analyze_post("Quantum fear overblown, says analyst, as Bitcoin security remains robust")["sentiment_label"] == "bullish"

    # Negation must NOT cross the comma clause boundary to flip "drops"
    res_clause = analyze_post("Bitcoin fails to hold $70K despite ETF approval, drops 8% on the week")
    assert res_clause["sentiment_label"] == "bearish"

    # Substring "no" inside "announces" must NOT negate "purchase"
    res_word = analyze_post("MicroStrategy announces purchase of 12,000 BTC for $780 million")
    assert res_word["sentiment_label"] == "bullish"
    assert "!+purchase" not in res_word["matched_keywords"]


def test_golden_set_evaluation():
    report = evaluate_golden_set()
    assert report is not None
    assert report["total"] == 50
    assert report["accuracy"] >= 0.85
    assert report["macro_f1"] >= 0.80
    assert "en" in report["by_language"]
    assert "zh-TW" in report["by_language"]
    assert report["negation_subset"]["accuracy"] >= 0.75
    assert isinstance(report["confusion_matrix"], dict)


def test_rss_filter_stats_and_scrape_cooldown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Bitcoin surges past resistance as ETF inflows grow</title>
        <link>https://example.com/btc-1</link>
        <description>Institutional demand stays strong.</description>
        <pubDate>Wed, 09 Dec 2026 12:00:00 GMT</pubDate>
      </item>
      <item>
        <title>Spotify lays off 400 employees in restructuring</title>
        <link>https://example.com/spotify-1</link>
        <description>Streaming company cuts staff.</description>
        <pubDate>Wed, 09 Dec 2026 11:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    posts, filtered_out = parse_rss_xml_with_stats(
        xml,
        {"source": "BlockTempo", "channel_group": "台灣繁中媒體", "language": "zh-TW"},
        filter_relevant=True,
    )
    assert len(posts) == 1
    assert filtered_out == 1

    # Mock external fetchers to test cooldown without network
    import src.scraper as scraper_mod

    monkeypatch.setattr(scraper_mod, "fetch_binance_klines", lambda interval="1d", limit=10: [])
    monkeypatch.setattr(scraper_mod, "fetch_binance_funding_rates", lambda limit=10: [])
    monkeypatch.setattr(scraper_mod, "fetch_fear_greed", lambda limit=10: [])
    monkeypatch.setattr(scraper_mod, "fetch_rss_feed", lambda fm, max_items=30: ([], 1))
    monkeypatch.setattr(scraper_mod, "fetch_hackernews_bitcoin", lambda limit=40: ([], 0))

    db_path = tmp_path / "cd.db"
    reset_scrape_cooldown()
    try:
        res = run_full_scrape(db_path=db_path, enforce_cooldown=True, cooldown_seconds=60)
        assert res["status"] == "success"
        assert res["filtered_out_total"] == len(scraper_mod.RSS_FEEDS)
        with pytest.raises(ScrapeCooldownError):
            run_full_scrape(db_path=db_path, enforce_cooldown=True, cooldown_seconds=60)
    finally:
        reset_scrape_cooldown()


def test_native_readonly_sql_security_and_timeout(tmp_path: Path):
    db_path = _seed_v2_db(tmp_path / "sec.db", days=30)

    # Legitimate query containing SQL keywords inside string literals MUST succeed
    ok = run_readonly_sql(
        "SELECT title FROM media_posts WHERE title LIKE '%update%' OR title LIKE '%delete%';",
        db_path=db_path,
    )
    assert ok["row_count"] >= 1

    # Write / DDL / multi-statement / PRAGMA / ATTACH must all be blocked
    for bad_sql in (
        "DELETE FROM klines;",
        "SELECT 1; DROP TABLE klines;",
        "PRAGMA user_version = 1;",
        "ATTACH DATABASE ':memory:' AS extra;",
    ):
        with pytest.raises(ValueError):
            run_readonly_sql(bad_sql, db_path=db_path)

    # Infinite recursive CTE must be aborted by progress handler timeout
    with pytest.raises(ValueError, match="逾時"):
        run_readonly_sql(
            "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM x) SELECT COUNT(*) FROM x;",
            db_path=db_path,
            timeout_seconds=0.15,
        )


def test_rolling_7d_window_and_within_group_sov(tmp_path: Path):
    db_path = _seed_v2_db(tmp_path / "sov.db", days=30)

    ch = run_catalog_query("01_channel_sentiment_comparison", db_path=db_path)["rows"]
    total_recent = sum(r["post_count"] for r in ch)
    # 16 recent posts (4 TW + 12 Global); stale 20-day-old post must be excluded
    assert total_recent == 16

    topic_rows = {
        r["primary_topic"]: r
        for r in run_catalog_query("02_topic_share_of_voice", db_path=db_path)["rows"]
    }
    macro = topic_rows["總經與利率政策"]
    tech = topic_rows["技術與鏈上生態"]
    assert macro["tw_share_pct"] == 50.0
    assert macro["global_share_pct"] == 16.7
    assert macro["share_gap_pp"] == -33.3
    assert tech["tw_share_pct"] == 50.0
    assert tech["global_share_pct"] == 83.3
    assert tech["share_gap_pp"] == 33.3


def test_unclosed_daily_candle_exclusion_and_low_sample_flag(tmp_path: Path):
    db_path = _seed_v2_db(tmp_path / "closed.db", days=30, include_unclosed_today=True)
    rows = run_catalog_query("03_regime_performance_matrix", db_path=db_path)["rows"]
    # Total closed days in regime matrix (excluding first day without prev_close & excluding unclosed today) = 29
    assert sum(r["sample_days"] for r in rows) == 29
    extreme_greed = [r for r in rows if "極度貪婪" in r["sentiment_regime"]]
    assert len(extreme_greed) == 1
    assert extreme_greed[0]["sample_days"] == 1
    assert extreme_greed[0]["low_sample_flag"] == 1


def test_correlation_min_sample_and_holm_bonferroni():
    assert MIN_CORR_SAMPLES == 14
    short = _safe_correlation(pd.Series(range(10)), pd.Series(range(10)), "short", "hyp")
    assert short["insufficient_sample"] is True
    assert short["spearman_rho"] is None
    assert short["significant_05"] is False

    synthetic = [
        {"name": "t1", "sample_size": 50, "insufficient_sample": False, "spearman_rho": 0.4, "spearman_p": 0.01},
        {"name": "t2", "sample_size": 50, "insufficient_sample": False, "spearman_rho": 0.25, "spearman_p": 0.03},
        {"name": "t3", "sample_size": 50, "insufficient_sample": False, "spearman_rho": 0.05, "spearman_p": 0.40},
    ]
    adjusted = _apply_holm_bonferroni(synthetic)
    assert adjusted[0]["spearman_p_adj"] == pytest.approx(0.03, abs=1e-4)
    assert adjusted[0]["significant_holm_05"] is True
    assert adjusted[1]["spearman_p_adj"] == pytest.approx(0.06, abs=1e-4)
    assert adjusted[1]["significant_raw_05"] is True
    assert adjusted[1]["significant_holm_05"] is False
    assert adjusted[2]["spearman_p_adj"] >= adjusted[2]["spearman_p"]


def test_dual_policy_guardrails_and_backtest(tmp_path: Path):
    # Exactly 1 red check (Fear & Greed <= 24), all others green
    bal_one = evaluate_marketing_guardrails(
        technical_summary={"rsi14": 50.0, "volatility_14_pct": 2.0},
        fear_greed_value=15,
        funding_rate_pct=0.005,
        tw_avg_sentiment=0.0,
        global_avg_sentiment=0.05,
        policy_mode="balanced",
    )
    str_one = evaluate_marketing_guardrails(
        technical_summary={"rsi14": 50.0, "volatility_14_pct": 2.0},
        fear_greed_value=15,
        funding_rate_pct=0.005,
        tw_avg_sentiment=0.0,
        global_avg_sentiment=0.05,
        policy_mode="strict",
    )
    assert bal_one["red_count"] == 1
    assert bal_one["overall_status"] == "yellow"
    assert str_one["overall_status"] == "red"

    # Two red checks -> Red under both policies
    bal_two = evaluate_marketing_guardrails(
        technical_summary={"rsi14": 50.0, "volatility_14_pct": 6.5},
        fear_greed_value=15,
        funding_rate_pct=0.005,
        tw_avg_sentiment=0.0,
        global_avg_sentiment=0.05,
        policy_mode="balanced",
    )
    assert bal_two["red_count"] == 2
    assert bal_two["overall_status"] == "red"

    db_path = _seed_v2_db(tmp_path / "bt.db", days=75)
    payload = get_guardrails_payload(policy_mode="balanced", db_path=db_path)
    bt = payload["backtest"]
    assert bt["total_days"] == 75
    assert "balanced" in bt["comparison"]
    assert "strict" in bt["comparison"]
    assert bt["comparison"]["strict"]["regimes"]["red"]["days"] >= bt["comparison"]["balanced"]["regimes"]["red"]["days"]
    assert "mann_whitney" in bt["active"]


def test_v2_flask_api_endpoints(tmp_path: Path):
    db_path = _seed_v2_db(tmp_path / "api.db", days=65)
    app = create_app(db_path=db_path)
    client = app.test_client()

    ev = client.get("/api/sentiment/eval")
    assert ev.status_code == 200
    assert ev.get_json()["total"] == 50

    an = client.get("/api/analytics").get_json()
    assert an["sentiment_validation"]["total"] == 50
    assert an["media_window"]["window_days"] == 7
    assert "share_gap_pp" in an["content_opportunities"][0]

    gr_strict = client.get("/api/guardrails?policy_mode=strict")
    assert gr_strict.status_code == 200
    assert gr_strict.get_json()["policy_mode"] == "strict"
    assert gr_strict.get_json()["backtest"]["active_mode"] == "strict"

    gr_eval = client.post(
        "/api/guardrails/evaluate",
        json={"policy_mode": "balanced", "thresholds": {"rsi_overbought": 68, "rsi_oversold": 32}},
    )
    assert gr_eval.status_code == 200
    assert gr_eval.get_json()["policy_mode"] == "balanced"
    assert gr_eval.get_json()["backtest"]["total_days"] == 65

    sql_lit = client.post(
        "/api/sql-queries/run",
        json={"sql": "SELECT title FROM media_posts WHERE title LIKE '%update%';"},
    )
    assert sql_lit.status_code == 200
    assert sql_lit.get_json()["row_count"] >= 1

    # Quoted identifier containing forbidden keyword must succeed
    sql_ident = client.post(
        "/api/sql-queries/run",
        json={"sql": 'SELECT title AS "update" FROM media_posts LIMIT 1;'},
    )
    assert sql_ident.status_code == 200

    # Memory OOM DoS attempt via randomblob must be rejected cleanly with HTTP 400
    sql_oom = client.post(
        "/api/sql-queries/run",
        json={"sql": "SELECT length(randomblob(900000000));"},
    )
    assert sql_oom.status_code == 400

    # Malformed payload types must return HTTP 400 (never 500)
    assert client.post("/api/guardrails/evaluate", json=["bad"]).status_code == 400
    assert client.post("/api/guardrails/evaluate", json={"policy_mode": 123}).status_code == 400


def test_cjk_longest_match_prevents_double_scoring():
    res = analyze_post("比特幣創歷史新高，現貨ETF單日淨流入")
    kws = [k.strip() for k in res["matched_keywords"].split(",") if k.strip()]
    assert "+歷史新高" in kws
    assert "+新高" not in kws
    assert "+淨流入" in kws
    assert "+流入" not in kws
