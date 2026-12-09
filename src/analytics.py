"""彙整 SQL 查詢結果並執行相關性統計檢定。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from src.db import get_connection, run_catalog_query
from src.guardrails import evaluate_marketing_guardrails
from src.indicators import build_technical_package


def _safe_correlation(
    x: pd.Series,
    y: pd.Series,
    name: str,
    hypothesis: str,
) -> dict[str, Any]:
    """Compute Pearson r, Spearman rho, p-values, and plain-Chinese statistical conclusion."""
    paired = pd.DataFrame({"x": x, "y": y}).dropna()
    n = int(len(paired))
    if n < 5 or paired["x"].nunique() < 2 or paired["y"].nunique() < 2:
        return {
            "name": name,
            "hypothesis": hypothesis,
            "sample_size": n,
            "pearson_r": None,
            "pearson_p": None,
            "spearman_rho": None,
            "spearman_p": None,
            "significant_05": False,
            "interpretation": f"有效配對樣本數不足（n={n}），暫無法進行統計顯著性檢定。",
        }

    pr, pp = stats.pearsonr(paired["x"].to_numpy(dtype=float), paired["y"].to_numpy(dtype=float))
    sr, sp = stats.spearmanr(paired["x"].to_numpy(dtype=float), paired["y"].to_numpy(dtype=float))
    pr_val = round(float(pr), 4)
    pp_val = round(float(pp), 4)
    sr_val = round(float(sr), 4)
    sp_val = round(float(sp), 4)
    sig = bool(pp_val < 0.05 or sp_val < 0.05)

    direction = "正相關" if sr_val > 0 else "負相關"
    strength = (
        "高度" if abs(sr_val) >= 0.5
        else "中度" if abs(sr_val) >= 0.25
        else "低度"
    )
    if sig:
        interp = f"達統計顯著水準（p < 0.05，n={n}），呈現{strength}{direction}（Spearman ρ={sr_val:+.3f}）。"
    else:
        interp = f"未達 95% 統計顯著水準（n={n}，Spearman ρ={sr_val:+.3f}, p={sp_val:.3f}），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。"

    return {
        "name": name,
        "hypothesis": hypothesis,
        "sample_size": n,
        "pearson_r": pr_val,
        "pearson_p": pp_val,
        "spearman_rho": sr_val,
        "spearman_p": sp_val,
        "significant_05": sig,
        "interpretation": interp,
    }


def get_klines_from_db(
    interval: str = "4h",
    limit: int = 365,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Load ordered klines for a given timeframe from SQLite."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT interval, open_time, open_date, open, high, low, close, volume, quote_volume
            FROM klines
            WHERE interval = ?
            ORDER BY open_time DESC
            LIMIT ?
            """,
            (interval, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def get_latest_context(db_path: str | Path | None = None) -> dict[str, Any]:
    """Gather latest Fear & Greed, Funding Rate, Media Stats, and Scrape Run metadata."""
    with get_connection(db_path) as conn:
        fg_row = conn.execute(
            "SELECT record_date, value, classification FROM fear_greed ORDER BY timestamp_sec DESC LIMIT 1"
        ).fetchone()
        fr_row = conn.execute(
            "SELECT funding_date, funding_time, funding_rate, mark_price FROM funding_rates ORDER BY funding_time DESC LIMIT 1"
        ).fetchone()
        run_row = conn.execute(
            "SELECT run_id, started_at, finished_at, status, summary_json FROM scrape_runs ORDER BY run_id DESC LIMIT 1"
        ).fetchone()
        media_summary = conn.execute(
            """
            SELECT
                COUNT(*) AS total_posts,
                ROUND(AVG(sentiment_score), 4) AS avg_sentiment,
                SUM(CASE WHEN sentiment_label = 'bullish' THEN 1 ELSE 0 END) AS bullish_count,
                SUM(CASE WHEN sentiment_label = 'neutral' THEN 1 ELSE 0 END) AS neutral_count,
                SUM(CASE WHEN sentiment_label = 'bearish' THEN 1 ELSE 0 END) AS bearish_count,
                ROUND(AVG(CASE WHEN channel_group = '台灣繁中媒體' THEN sentiment_score END), 4) AS tw_avg_sentiment,
                ROUND(AVG(CASE WHEN channel_group = '國際加密媒體' THEN sentiment_score END), 4) AS global_avg_sentiment,
                ROUND(AVG(CASE WHEN channel_group = '科技社群討論' THEN sentiment_score END), 4) AS community_avg_sentiment
            FROM media_posts
            """
        ).fetchone()
        top_topic_row = conn.execute(
            """
            SELECT primary_topic, COUNT(*) AS cnt
            FROM media_posts
            GROUP BY primary_topic
            ORDER BY cnt DESC
            LIMIT 1
            """
        ).fetchone()

    funding_pct = round(float(fr_row["funding_rate"]) * 100.0, 5) if fr_row else None
    return {
        "fear_greed": dict(fg_row) if fg_row else None,
        "funding_rate": {
            "funding_date": fr_row["funding_date"],
            "funding_time": fr_row["funding_time"],
            "funding_rate_pct": funding_pct,
            "mark_price": fr_row["mark_price"],
        } if fr_row else None,
        "latest_scrape_run": dict(run_row) if run_row else None,
        "media_summary": dict(media_summary) if media_summary else {},
        "top_topic": top_topic_row["primary_topic"] if top_topic_row else "價格走勢與市場情緒",
    }


def get_overview_payload(db_path: str | Path | None = None) -> dict[str, Any]:
    """Build executive overview payload combining market, sentiment, and guardrails."""
    candles_1d = get_klines_from_db("1d", limit=365, db_path=db_path)
    candles_4h = get_klines_from_db("4h", limit=300, db_path=db_path)
    active_candles = candles_4h if candles_4h else candles_1d
    tech = build_technical_package(active_candles, fib_mode="auto", fib_lookback=100)
    daily_tech = build_technical_package(candles_1d, fib_mode="auto", fib_lookback=100) if candles_1d else tech

    ctx = get_latest_context(db_path=db_path)
    fg_val = ctx["fear_greed"]["value"] if ctx["fear_greed"] else None
    fr_pct = ctx["funding_rate"]["funding_rate_pct"] if ctx["funding_rate"] else None
    ms = ctx["media_summary"]

    guardrails = evaluate_marketing_guardrails(
        technical_summary=daily_tech.get("summary", {}),
        fear_greed_value=fg_val,
        funding_rate_pct=fr_pct,
        tw_avg_sentiment=ms.get("tw_avg_sentiment"),
        global_avg_sentiment=ms.get("global_avg_sentiment"),
        top_topic=ctx["top_topic"],
    )

    return {
        "market_summary": daily_tech.get("summary", {}),
        "intraday_4h_summary": tech.get("summary", {}),
        "fear_greed": ctx["fear_greed"],
        "funding_rate": ctx["funding_rate"],
        "media_summary": ms,
        "top_topic": ctx["top_topic"],
        "guardrails": guardrails,
        "latest_scrape_run": ctx["latest_scrape_run"],
    }


def get_sentiment_payload(
    channel: str = "all",
    topic: str = "all",
    sentiment: str = "all",
    query: str = "",
    limit: int = 80,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return channel comparison, topic SOV, daily sentiment trend, and filtered real posts."""
    channel_comp = run_catalog_query("01_channel_sentiment_comparison", db_path=db_path)["rows"]
    topic_sov = run_catalog_query("02_topic_share_of_voice", db_path=db_path)["rows"]

    where_clauses: list[str] = []
    params: list[Any] = []
    if channel and channel != "all":
        where_clauses.append("(channel_group = ? OR source = ?)")
        params.extend([channel, channel])
    if topic and topic != "all":
        where_clauses.append("primary_topic = ?")
        params.append(topic)
    if sentiment and sentiment != "all":
        where_clauses.append("sentiment_label = ?")
        params.append(sentiment)
    if query.strip():
        like = f"%{query.strip()}%"
        where_clauses.append("(title LIKE ? OR summary LIKE ? OR matched_keywords LIKE ?)")
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    with get_connection(db_path) as conn:
        posts = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT post_id, source, channel_group, language, title, summary, url,
                       published_at, published_date, engagement_score, sentiment_score,
                       sentiment_label, primary_topic, matched_keywords
                FROM media_posts
                {where_sql}
                ORDER BY published_at DESC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
        ]
        fg_series = [
            dict(r)
            for r in conn.execute(
                """
                SELECT record_date, value, classification
                FROM fear_greed
                ORDER BY record_date DESC
                LIMIT 60
                """
            ).fetchall()
        ]
        funding_series = [
            dict(r)
            for r in conn.execute(
                """
                SELECT funding_date, ROUND(AVG(funding_rate) * 100.0, 5) AS avg_funding_rate_pct
                FROM funding_rates
                GROUP BY funding_date
                ORDER BY funding_date DESC
                LIMIT 60
                """
            ).fetchall()
        ]

    return {
        "channel_comparison": channel_comp,
        "topic_sov": topic_sov,
        "fear_greed_series": list(reversed(fg_series)),
        "funding_rate_series": list(reversed(funding_series)),
        "posts": posts,
        "filtered_count": len(posts),
    }


def get_analytics_payload(db_path: str | Path | None = None) -> dict[str, Any]:
    """Run statistical correlation tests, regime performance matrix, and marketing strategy insights."""
    regime_matrix = run_catalog_query("03_regime_performance_matrix", db_path=db_path)["rows"]
    daily_wide = run_catalog_query("04_daily_sentiment_vs_price", db_path=db_path)["rows"]
    channel_comp = run_catalog_query("01_channel_sentiment_comparison", db_path=db_path)["rows"]
    topic_sov = run_catalog_query("02_topic_share_of_voice", db_path=db_path)["rows"]

    df = pd.DataFrame(daily_wide)
    correlations: list[dict[str, Any]] = []
    if not df.empty:
        correlations.append(
            _safe_correlation(
                df["fear_greed_value"],
                df["daily_return_pct"],
                name="Fear & Greed 指數 vs BTC 當日報酬率",
                hypothesis="檢驗市場情緒是否同步反映當日漲跌",
            )
        )
        correlations.append(
            _safe_correlation(
                df["fear_greed_value"],
                df["next_day_return_pct"],
                name="Fear & Greed 指數 vs BTC 隔日報酬率（領先性檢定）",
                hypothesis="檢驗情緒指數是否對隔日價格具備領先／反轉預測力",
            )
        )
        correlations.append(
            _safe_correlation(
                df["avg_funding_rate_pct"],
                df["intraday_range_pct"],
                name="合約資金費率 vs BTC 日內振幅（波動度）",
                hypothesis="檢驗槓桿擁擠度是否與市場劇烈波動相關",
            )
        )
        correlations.append(
            _safe_correlation(
                df["avg_funding_rate_pct"],
                df["daily_return_pct"],
                name="合約資金費率 vs BTC 當日報酬率",
                hypothesis="檢驗衍生品多空費率與現貨漲跌之連動關係",
            )
        )
        if "avg_media_sentiment" in df.columns:
            correlations.append(
                _safe_correlation(
                    df["avg_media_sentiment"],
                    df["daily_return_pct"],
                    name="即時媒體輿情分數 vs BTC 當日報酬率",
                    hypothesis="檢驗新聞標題情緒與 BTC 價格走勢的同日關聯",
                )
            )

    # Derive content marketing gap insights (TW vs Global topic & sentiment gap)
    content_opportunities: list[dict[str, Any]] = []
    for row in topic_sov:
        tw_c = int(row.get("tw_media_count") or 0)
        gl_c = int(row.get("global_media_count") or 0) + int(row.get("community_count") or 0)
        avg_s = float(row.get("avg_sentiment") or 0.0)
        if gl_c > tw_c * 1.5 and gl_c >= 4:
            opp_type = "外媒討論熱、台媒篇數較少"
            action = f"外媒與社群對「{row['primary_topic']}」已有 {gl_c} 篇，台灣媒體目前僅 {tw_c} 篇，可優先整理中文重點摘要補齊資訊差。"
        elif abs(avg_s) >= 0.2:
            tone = "偏多" if avg_s > 0 else "偏空"
            opp_type = f"情緒明顯{tone}"
            action = f"「{row['primary_topic']}」佔總聲量 {row['sov_pct']}% 且語氣偏{tone}（{avg_s:+.2f}），建議對照目前技術位階補充另一側風險。"
        else:
            opp_type = "多空觀點拉鋸"
            action = f"「{row['primary_topic']}」佔總聲量 {row['sov_pct']}%、正反立場接近（{avg_s:+.2f}），適合整理雙方核心論點做成對照表。"
        content_opportunities.append({
            "topic": row["primary_topic"],
            "sov_pct": row["sov_pct"],
            "avg_sentiment": avg_s,
            "tw_count": tw_c,
            "global_and_community_count": gl_c,
            "opportunity_type": opp_type,
            "recommended_action": action,
        })

    return {
        "regime_matrix": regime_matrix,
        "correlations": correlations,
        "daily_series": list(reversed(daily_wide)),
        "channel_comparison": channel_comp,
        "content_opportunities": content_opportunities,
    }
