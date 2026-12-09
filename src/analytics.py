"""彙整 SQL 查詢結果、執行嚴謹相關性統計檢定（Spearman 為主 + Holm-Bonferroni 校正）與紅綠燈回測。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from scipy import stats

from src.db import get_connection, run_catalog_query
from src.guardrails import DEFAULT_POLICY_MODE, backtest_guardrails, evaluate_marketing_guardrails
from src.indicators import build_technical_package
from src.sentiment import DEFAULT_TOPIC
from src.sentiment_eval import evaluate_golden_set

MIN_CORR_SAMPLES = 14


def _safe_correlation(
    x: pd.Series,
    y: pd.Series,
    name: str,
    hypothesis: str,
) -> dict[str, Any]:
    """Compute Spearman rho (primary) & Pearson r (reference) with minimum power floor (n >= 14)."""
    paired = pd.DataFrame({"x": x, "y": y}).dropna()
    n = int(len(paired))
    if n < MIN_CORR_SAMPLES or paired["x"].nunique() < 2 or paired["y"].nunique() < 2:
        reason = (
            f"樣本累積觀察中（n={n} < {MIN_CORR_SAMPLES}），統計檢定力不足，暫不做推論檢定。"
            if n < MIN_CORR_SAMPLES
            else f"數值缺乏變異（n={n}），暫無法計算相關係數。"
        )
        return {
            "name": name,
            "hypothesis": hypothesis,
            "sample_size": n,
            "min_sample_size": MIN_CORR_SAMPLES,
            "insufficient_sample": True,
            "primary_method": "Spearman ρ",
            "pearson_r": None,
            "pearson_p": None,
            "spearman_rho": None,
            "spearman_p": None,
            "spearman_p_adj": None,
            "significant_raw_05": False,
            "significant_holm_05": False,
            "significant_05": False,
            "interpretation": reason,
        }

    x_arr = paired["x"].to_numpy(dtype=float)
    y_arr = paired["y"].to_numpy(dtype=float)
    pr, pp = stats.pearsonr(x_arr, y_arr)
    sr, sp = stats.spearmanr(x_arr, y_arr)
    pr_val = round(float(pr), 4)
    pp_val = round(float(pp), 4)
    sr_val = round(float(sr), 4)
    sp_val = round(float(sp), 4)

    return {
        "name": name,
        "hypothesis": hypothesis,
        "sample_size": n,
        "min_sample_size": MIN_CORR_SAMPLES,
        "insufficient_sample": False,
        "primary_method": "Spearman ρ",
        "pearson_r": pr_val,
        "pearson_p": pp_val,
        "spearman_rho": sr_val,
        "spearman_p": sp_val,
        "spearman_p_adj": sp_val,
        "significant_raw_05": bool(sp_val < 0.05),
        "significant_holm_05": bool(sp_val < 0.05),
        "significant_05": bool(sp_val < 0.05),
        "interpretation": "",
    }


def _apply_holm_bonferroni(correlations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply Holm-Bonferroni step-down multiple-testing correction across valid Spearman tests."""
    valid_indices = [
        i for i, item in enumerate(correlations)
        if not item.get("insufficient_sample") and item.get("spearman_p") is not None
    ]
    m = len(valid_indices)
    if m == 0:
        return correlations

    ordered = sorted(valid_indices, key=lambda idx: float(correlations[idx]["spearman_p"]))
    running_max = 0.0
    for rank, idx in enumerate(ordered):
        raw_p = float(correlations[idx]["spearman_p"])
        adj_p = min(1.0, max(running_max, raw_p * (m - rank)))
        running_max = adj_p
        adj_rounded = round(adj_p, 4)

        item = correlations[idx]
        sr_val = float(item["spearman_rho"])
        n = int(item["sample_size"])
        raw_sig = raw_p < 0.05
        holm_sig = adj_rounded < 0.05

        item["spearman_p_adj"] = adj_rounded
        item["significant_raw_05"] = raw_sig
        item["significant_holm_05"] = holm_sig
        item["significant_05"] = holm_sig
        item["tests_in_family"] = m

        direction = "正相關" if sr_val > 0 else "負相關"
        strength = (
            "高度" if abs(sr_val) >= 0.5
            else "中度" if abs(sr_val) >= 0.25
            else "低度"
        )
        if holm_sig:
            item["interpretation"] = (
                f"通過 Holm-Bonferroni 多重檢定校正（m={m}，n={n}），呈統計顯著之{strength}{direction}"
                f"（Spearman ρ={sr_val:+.3f}, p={raw_p:.4f}, p_adj={adj_rounded:.4f}）。"
            )
        elif raw_sig:
            item["interpretation"] = (
                f"單次 Spearman 檢定達邊際顯著（ρ={sr_val:+.3f}, p={raw_p:.4f}），"
                f"但經 Holm-Bonferroni 校正後未達顯著（p_adj={adj_rounded:.4f}, m={m}），實務解讀宜保守。"
            )
        else:
            item["interpretation"] = (
                f"未達 95% 統計顯著水準（n={n}，Spearman ρ={sr_val:+.3f}, p={raw_p:.3f}, p_adj={adj_rounded:.3f}），"
                f"代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。"
            )

    return correlations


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


def _get_historical_signal_maps(db_path: str | Path | None = None) -> tuple[dict[str, int], dict[str, float]]:
    """Load date -> Fear & Greed value and date -> daily avg funding rate (%) maps."""
    with get_connection(db_path) as conn:
        fg_rows = conn.execute("SELECT record_date, value FROM fear_greed").fetchall()
        fr_rows = conn.execute(
            """
            SELECT funding_date, AVG(funding_rate) * 100.0 AS avg_fr_pct
            FROM funding_rates
            GROUP BY funding_date
            """
        ).fetchall()
    fg_map = {str(r["record_date"]): int(r["value"]) for r in fg_rows}
    fr_map = {str(r["funding_date"]): float(r["avg_fr_pct"]) for r in fr_rows}
    return fg_map, fr_map


def get_latest_context(db_path: str | Path | None = None) -> dict[str, Any]:
    """Gather latest Fear & Greed, Funding Rate, rolling 7-day Media Stats, and Scrape Run metadata."""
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
        all_time_cnt = conn.execute("SELECT COUNT(*) FROM media_posts").fetchone()[0]
        bounds_row = conn.execute(
            """
            SELECT
                date(MAX(published_date), '-6 days') AS window_start,
                MAX(published_date) AS window_end
            FROM media_posts
            WHERE published_date <= date('now')
            """
        ).fetchone()
        w_start = bounds_row["window_start"] if bounds_row else None
        w_end = bounds_row["window_end"] if bounds_row else None

        if w_start and w_end:
            media_summary_row = conn.execute(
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
                WHERE published_date BETWEEN ? AND ?
                """,
                (w_start, w_end),
            ).fetchone()
            topic_rows = conn.execute(
                """
                SELECT primary_topic, COUNT(*) AS cnt
                FROM media_posts
                WHERE published_date BETWEEN ? AND ?
                GROUP BY primary_topic
                ORDER BY cnt DESC
                """,
                (w_start, w_end),
            ).fetchall()
        else:
            media_summary_row = None
            topic_rows = []

    media_summary = dict(media_summary_row) if media_summary_row else {
        "total_posts": 0,
        "avg_sentiment": 0.0,
        "bullish_count": 0,
        "neutral_count": 0,
        "bearish_count": 0,
        "tw_avg_sentiment": None,
        "global_avg_sentiment": None,
        "community_avg_sentiment": None,
    }
    media_summary["window_days"] = 7
    media_summary["window_start_date"] = w_start
    media_summary["window_end_date"] = w_end
    media_summary["all_time_posts"] = int(all_time_cnt)

    # Prefer the top concrete topic over fallback DEFAULT_TOPIC when concrete topics exist.
    top_topic = "價格走勢與市場情緒"
    if topic_rows:
        concrete = [r for r in topic_rows if r["primary_topic"] != DEFAULT_TOPIC]
        top_topic = concrete[0]["primary_topic"] if concrete else topic_rows[0]["primary_topic"]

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
        "media_summary": media_summary,
        "top_topic": top_topic,
    }


def get_guardrails_payload(
    thresholds: dict[str, Any] | None = None,
    policy_mode: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate live guardrails and attach 180-day historical backtest under active & comparison policies."""
    candles_1d = get_klines_from_db("1d", limit=365, db_path=db_path)
    daily_tech = build_technical_package(candles_1d, fib_mode="auto", fib_lookback=100)
    ctx = get_latest_context(db_path=db_path)
    fg_val = ctx["fear_greed"]["value"] if ctx["fear_greed"] else None
    fr_pct = ctx["funding_rate"]["funding_rate_pct"] if ctx["funding_rate"] else None
    ms = ctx["media_summary"]

    mode = policy_mode or DEFAULT_POLICY_MODE
    evaluated = evaluate_marketing_guardrails(
        technical_summary=daily_tech.get("summary", {}),
        fear_greed_value=fg_val,
        funding_rate_pct=fr_pct,
        tw_avg_sentiment=ms.get("tw_avg_sentiment"),
        global_avg_sentiment=ms.get("global_avg_sentiment"),
        top_topic=ctx["top_topic"],
        thresholds=thresholds,
        policy_mode=mode,
    )
    fg_map, fr_map = _get_historical_signal_maps(db_path=db_path)
    backtest = backtest_guardrails(
        klines_1d=candles_1d,
        fg_by_date=fg_map,
        funding_by_date=fr_map,
        thresholds=evaluated["thresholds"],
        policy_mode=evaluated["policy_mode"],
        max_days=180,
    )
    return {
        **evaluated,
        "media_window": {
            "window_days": ms.get("window_days", 7),
            "start_date": ms.get("window_start_date"),
            "end_date": ms.get("window_end_date"),
            "window_posts": ms.get("total_posts", 0),
        },
        "backtest": backtest,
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
        policy_mode=DEFAULT_POLICY_MODE,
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
    """Return rolling 7d channel comparison, within-group topic SOV, sentiment trends, and filtered posts."""
    channel_comp = run_catalog_query("01_channel_sentiment_comparison", db_path=db_path)["rows"]
    topic_sov = run_catalog_query("02_topic_share_of_voice", db_path=db_path)["rows"]
    ctx = get_latest_context(db_path=db_path)
    ms = ctx["media_summary"]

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
        "media_window": {
            "window_days": ms.get("window_days", 7),
            "start_date": ms.get("window_start_date"),
            "end_date": ms.get("window_end_date"),
            "window_posts": ms.get("total_posts", 0),
            "all_time_posts": ms.get("all_time_posts", 0),
        },
        "channel_comparison": channel_comp,
        "topic_sov": topic_sov,
        "fear_greed_series": list(reversed(fg_series)),
        "funding_rate_series": list(reversed(funding_series)),
        "posts": posts,
        "filtered_count": len(posts),
    }


def get_analytics_payload(db_path: str | Path | None = None) -> dict[str, Any]:
    """Run statistical correlation tests (Spearman + Holm-Bonferroni), regime matrix, and gap opportunities."""
    regime_matrix = run_catalog_query("03_regime_performance_matrix", db_path=db_path)["rows"]
    daily_wide = run_catalog_query("04_daily_sentiment_vs_price", db_path=db_path)["rows"]
    channel_comp = run_catalog_query("01_channel_sentiment_comparison", db_path=db_path)["rows"]
    topic_sov = run_catalog_query("02_topic_share_of_voice", db_path=db_path)["rows"]
    ctx = get_latest_context(db_path=db_path)
    ms = ctx["media_summary"]

    df = pd.DataFrame(daily_wide)
    correlations: list[dict[str, Any]] = []
    if not df.empty:
        correlations.append(
            _safe_correlation(
                df["fear_greed_value"],
                df["daily_return_pct"],
                name="Fear & Greed 指數 vs BTC 當日報酬率",
                hypothesis="檢驗市場情緒是否同步反映當日漲跌（已收盤日 K，近 180 日）",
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
                    hypothesis="檢驗新聞標題情緒與 BTC 價格走勢的同日關聯（需累積滿 14 天始作推論）",
                )
            )
        correlations = _apply_holm_bonferroni(correlations)

    # Derive content marketing gap insights using Within-group SOV % (eliminates 10 vs 30 RSS feed size bias)
    content_opportunities: list[dict[str, Any]] = []
    for row in topic_sov:
        tw_c = int(row.get("tw_media_count") or 0)
        gl_c = int(row.get("global_media_count") or 0) + int(row.get("community_count") or 0)
        tw_share = float(row.get("tw_share_pct") or 0.0)
        gl_share = float(row.get("global_share_pct") or 0.0)
        gap_pp = round(float(row.get("share_gap_pp") or (gl_share - tw_share)), 1)
        rel_lift = row.get("relative_lift")
        avg_s = float(row.get("avg_sentiment") or 0.0)

        if row["primary_topic"] == DEFAULT_TOPIC:
            opp_type = "長尾／一般幣圈動態"
            action = (
                f"「{row['primary_topic']}」佔整體聲量 {row['sov_pct']}%（台媒 {tw_share:.1f}% vs 外媒 {gl_share:.1f}%），"
                f"屬非核心主題長尾快訊，建議以每週精選摘要形式彙整即可。"
            )
        elif gap_pp >= 8.0 and gl_c >= 3:
            opp_type = "外媒比重較高（資訊差機會）"
            lift_txt = f"（約 {rel_lift:.2f}x）" if rel_lift is not None else ""
            action = (
                f"外媒與社群將 {gl_share:.1f}% 版面聚焦於「{row['primary_topic']}」，"
                f"高於台灣媒體的 {tw_share:.1f}%（+{gap_pp:.1f} pp{lift_txt}），"
                f"適合優先整理中文重點懶人包補齊跨區資訊差。"
            )
        elif gap_pp <= -8.0 and tw_c >= 3:
            opp_type = "台媒關注度領先外媒"
            action = (
                f"台灣媒體對「{row['primary_topic']}」的版面比重達 {tw_share:.1f}%，"
                f"高於外媒的 {gl_share:.1f}%（{gap_pp:+.1f} pp），"
                f"適合補充海外數據與反方觀點，避免在地社群同溫層偏誤。"
            )
        elif abs(avg_s) >= 0.2:
            tone = "偏多" if avg_s > 0 else "偏空"
            opp_type = f"情緒明顯{tone}"
            action = (
                f"「{row['primary_topic']}」佔整體聲量 {row['sov_pct']}% 且語氣明顯{tone}（{avg_s:+.2f}），"
                f"建議對照技術位階補充另一側風險與數據佐證。"
            )
        else:
            opp_type = "台外媒敘事接近・多空拉鋸"
            action = (
                f"「{row['primary_topic']}」在台媒（{tw_share:.1f}%）與外媒（{gl_share:.1f}%）比重相近、"
                f"情緒中性拉鋸（{avg_s:+.2f}），適合整理多空雙方核心論點做成對照表。"
            )

        content_opportunities.append({
            "topic": row["primary_topic"],
            "sov_pct": row["sov_pct"],
            "avg_sentiment": avg_s,
            "tw_count": tw_c,
            "global_and_community_count": gl_c,
            "tw_share_pct": tw_share,
            "global_share_pct": gl_share,
            "share_gap_pp": gap_pp,
            "relative_lift": rel_lift,
            "opportunity_type": opp_type,
            "recommended_action": action,
        })

    return {
        "media_window": {
            "window_days": ms.get("window_days", 7),
            "start_date": ms.get("window_start_date"),
            "end_date": ms.get("window_end_date"),
            "window_posts": ms.get("total_posts", 0),
        },
        "regime_matrix": regime_matrix,
        "correlations": correlations,
        "daily_series": list(reversed(daily_wide)),
        "channel_comparison": channel_comp,
        "content_opportunities": content_opportunities,
        "sentiment_validation": evaluate_golden_set(),
    }
