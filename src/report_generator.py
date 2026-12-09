"""從目前 SQLite 資料產出 docs/INSIGHTS_REPORT.md。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from src.analytics import get_analytics_payload, get_overview_payload, get_sentiment_payload
from src.db import PROJECT_ROOT


def generate_insights_report(
    db_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> Path:
    overview = get_overview_payload(db_path=db_path)
    analytics = get_analytics_payload(db_path=db_path)
    sentiment = get_sentiment_payload(limit=12, db_path=db_path)

    ms = overview["market_summary"]
    fg = overview["fear_greed"] or {}
    fr = overview["funding_rate"] or {}
    media = overview["media_summary"] or {}
    gr = overview["guardrails"]
    pb = gr["marketing_playbook"]

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [
        "# BTC 技術面與公開輿情分析筆記",
        "",
        f"- 產出時間：{now_str}",
        "- 資料來源：Binance 現貨 K 線與永續合約資金費率、Alternative.me Fear & Greed、動區動趨、鏈新聞、區塊客、Cointelegraph、Decrypt、NewsBTC、Hacker News",
        "",
        "## 1. 目前盤面與情緒快照",
        "",
        "| 指標 | 最新數值 | 備註 |",
        "|---|---|---|",
        f"| BTC 日線收盤價 | ${ms.get('latest_close', 'N/A'):,.2f} USDT ({ms.get('bar_change_pct', 0):+.2f}%) | {ms.get('trend_regime', 'N/A')} |",
        f"| 200 EMA | ${ms.get('ema200', 'N/A')}（乖離 {ms.get('price_vs_ema200_pct', 'N/A')}%） | 斐波那契：{ms.get('fib_zone', 'N/A')} |",
        f"| RSI (14) / MACD | {ms.get('rsi14', 'N/A')} / {ms.get('macd_state', 'N/A')} | 14 期波動度：{ms.get('volatility_14_pct', 'N/A')}% |",
        f"| Fear & Greed | {fg.get('value', 'N/A')}（{fg.get('classification', 'N/A')}） | 日期：{fg.get('record_date', 'N/A')} |",
        f"| 永續合約資金費率 | {fr.get('funding_rate_pct', 'N/A')}% / 8h | 正值為多方付費、負值為空方付費 |",
        f"| 媒體輿情統計 | 共 {media.get('total_posts', 0)} 篇，均分 {media.get('avg_sentiment', 0):+.3f} | 台媒 {media.get('tw_avg_sentiment', 'N/A')} vs 外媒 {media.get('global_avg_sentiment', 'N/A')} |",
        f"| 推播紅綠燈狀態 | **{gr['overall_label']}** | 紅 {gr['red_count']} / 黃 {gr['yellow_count']} / 綠 {gr['green_count']} |",
        "",
        "## 2. 各媒體與社群聲量比較",
        "",
        "| 群組 | 來源 | 語系 | 篇數 | 佔比 (SOV) | 平均情緒 | 偏多% | 偏空% |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]

    for row in analytics["channel_comparison"]:
        lines.append(
            f"| {row['channel_group']} | {row['source']} | {row['language']} | {row['post_count']} | "
            f"{row['share_of_voice_pct']}% | {row['avg_sentiment']:+.3f} | {row['bullish_pct']}% | {row['bearish_pct']}% |"
        )

    lines.extend([
        "",
        "## 3. 恐慌貪婪區間 × BTC 歷史報酬表現",
        "",
        "| 情緒區間 | 天數 | 平均 F&G | 平均當日報酬 | 平均隔日報酬 | 平均日內振幅 | 隔日上漲勝率 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for row in analytics["regime_matrix"]:
        lines.append(
            f"| {row['sentiment_regime']} | {row['sample_days']} | {row['avg_fg_index']} | "
            f"{row['avg_daily_return_pct']:+.3f}% | {row['avg_next_day_return_pct']:+.3f}% | "
            f"{row['avg_intraday_range_pct']:.3f}% | {row['next_day_win_rate_pct']}% |"
        )

    lines.extend([
        "",
        "## 4. 相關性統計檢定（Pearson / Spearman）",
        "",
        "| 檢定項目 | 樣本數 n | Pearson r (p) | Spearman ρ (p) | 判讀 |",
        "|---|---:|---:|---:|---|",
    ])
    for corr in analytics["correlations"]:
        pr_txt = f"{corr['pearson_r']:+.3f} (p={corr['pearson_p']:.3f})" if corr["pearson_r"] is not None else "N/A"
        sr_txt = f"{corr['spearman_rho']:+.3f} (p={corr['spearman_p']:.3f})" if corr["spearman_rho"] is not None else "N/A"
        lines.append(
            f"| {corr['name']} | {corr['sample_size']} | {pr_txt} | {sr_txt} | {corr['interpretation']} |"
        )

    lines.extend([
        "",
        "## 5. 當下內容選題與推播建議",
        "",
        f"- 燈號狀態：{gr['overall_label']}",
        f"- 主要話題：{pb['top_topic_focus']}",
        f"- 切角方向：{pb['recommended_angle']}",
        f"- 建議語氣：{pb['recommended_tone']}",
        f"- 優先通路：{pb['priority_channel']}",
        f"- 推播節奏：{pb['push_cadence']}",
        f"- 建議警語：{pb['compliance_disclaimer']}",
        "",
        "### 各主題台外媒分布觀察",
        "",
    ])
    for opp in analytics["content_opportunities"]:
        lines.append(
            f"- **{opp['topic']}**（SOV {opp['sov_pct']}%｜{opp['opportunity_type']}）：{opp['recommended_action']}"
        )

    lines.extend([
        "",
        "### 近期文章樣本（前 8 篇）",
        "",
    ])
    for p in sentiment["posts"][:8]:
        lines.append(
            f"- `[{p['source']}]` `[{p['primary_topic']}]`（{p['sentiment_score']:+.2f}）[{p['title']}]({p['url']})"
        )

    out = Path(output_path) if output_path else (PROJECT_ROOT / "docs" / "INSIGHTS_REPORT.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    path = generate_insights_report()
    print(f"Report written to: {path}")
