"""從目前 SQLite 資料產出 docs/INSIGHTS_REPORT.md（含回測、Holm-Bonferroni 校正與 Golden Set 驗證）。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from src.analytics import (
    get_analytics_payload,
    get_guardrails_payload,
    get_overview_payload,
    get_sentiment_payload,
)
from src.db import PROJECT_ROOT


def generate_insights_report(
    db_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> Path:
    overview = get_overview_payload(db_path=db_path)
    analytics = get_analytics_payload(db_path=db_path)
    sentiment = get_sentiment_payload(limit=12, db_path=db_path)
    gr_full = get_guardrails_payload(db_path=db_path)

    ms = overview["market_summary"]
    fg = overview["fear_greed"] or {}
    fr = overview["funding_rate"] or {}
    media = overview["media_summary"] or {}
    pb = gr_full["marketing_playbook"]
    bt = gr_full.get("backtest") or {}
    sv = analytics.get("sentiment_validation")

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    w_start = media.get("window_start_date") or "N/A"
    w_end = media.get("window_end_date") or "N/A"
    lines: list[str] = [
        "# BTC 技術面與公開輿情分析筆記",
        "",
        f"- 產出時間：{now_str}",
        f"- 媒體輿情滾動視窗：近 7 日（`{w_start}` ~ `{w_end}`，共 {media.get('total_posts', 0)} 篇已過濾加密／總經相關文章）",
        "- 資料來源：Binance 公開現貨 K 線（`data-api.binance.vision`）與永續合約資金費率（OKX 備援）、Alternative.me Fear & Greed、動區動趨、鏈新聞、區塊客、Cointelegraph、Decrypt、NewsBTC、Hacker News",
        "",
        "## 1. 目前盤面與情緒快照",
        "",
        "| 指標 | 最新數值 | 備註 |",
        "|---|---|---|",
        f"| BTC 日線收盤價 | ${ms.get('latest_close', 0):,.2f} USDT ({ms.get('bar_change_pct', 0):+.2f}%) | {ms.get('trend_regime', 'N/A')} |",
        f"| 200 EMA | ${ms.get('ema200', 'N/A')}（乖離 {ms.get('price_vs_ema200_pct', 'N/A')}%） | 斐波那契：{ms.get('fib_zone', 'N/A')} |",
        f"| RSI (14) / MACD | {ms.get('rsi14', 'N/A')} / {ms.get('macd_state', 'N/A')} | 14 期波動度：{ms.get('volatility_14_pct', 'N/A')}% |",
        f"| Fear & Greed | {fg.get('value', 'N/A')}（{fg.get('classification', 'N/A')}） | 日期：{fg.get('record_date', 'N/A')} |",
        f"| 永續合約資金費率 | {fr.get('funding_rate_pct', 'N/A')}% / 8h | 正值為多方付費、負值為空方付費 |",
        f"| 媒體輿情統計（近 7 日） | 共 {media.get('total_posts', 0)} 篇，均分 {media.get('avg_sentiment', 0) or 0:+.3f} | 台媒 {media.get('tw_avg_sentiment', 'N/A')} vs 外媒 {media.get('global_avg_sentiment', 'N/A')} |",
        f"| 推播紅綠燈狀態（{gr_full['policy_mode']}） | **{gr_full['overall_label']}** | 紅 {gr_full['red_count']} / 黃 {gr_full['yellow_count']} / 綠 {gr_full['green_count']} |",
        "",
        "## 2. 各媒體與社群聲量比較（近 7 日滾動視窗）",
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
        "## 3. 恐慌貪婪區間 × BTC 歷史報酬表現（僅已收盤日 K）",
        "",
        "| 情緒區間 | 天數 | 樣本標記 | 平均 F&G | 平均當日報酬 | 平均隔日報酬 | 平均日內振幅 | 隔日上漲勝率 |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ])
    for row in analytics["regime_matrix"]:
        flag_txt = "⚠ 低樣本 (n<10)" if row.get("low_sample_flag") else "正常"
        lines.append(
            f"| {row['sentiment_regime']} | {row['sample_days']} | {flag_txt} | {row['avg_fg_index']} | "
            f"{row['avg_daily_return_pct']:+.3f}% | {row['avg_next_day_return_pct']:+.3f}% | "
            f"{row['avg_intraday_range_pct']:.3f}% | {row['next_day_win_rate_pct']}% |"
        )

    lines.extend([
        "",
        "## 4. 相關性統計檢定（Spearman 為主 + Holm-Bonferroni 校正，最低樣本 n ≥ 14）",
        "",
        "| 檢定項目 | 樣本數 n | Spearman ρ (p / p_adj) | Pearson r (p) | 判讀 |",
        "|---|---:|---|---|---|",
    ])
    for corr in analytics["correlations"]:
        if corr.get("insufficient_sample") or corr["spearman_rho"] is None:
            sr_txt = "樣本不足"
            pr_txt = "—"
        else:
            sr_txt = f"{corr['spearman_rho']:+.3f} (p={corr['spearman_p']:.4f} / adj={corr['spearman_p_adj']:.4f})"
            pr_txt = f"{corr['pearson_r']:+.3f} (p={corr['pearson_p']:.4f})"
        lines.append(
            f"| {corr['name']} | {corr['sample_size']} | {sr_txt} | {pr_txt} | {corr['interpretation']} |"
        )

    # 5. Guardrail 180-day backtest & alert fatigue comparison
    if bt and bt.get("comparison"):
        comp = bt["comparison"]
        bal = comp["balanced"]
        st = comp["strict"]
        lines.extend([
            "",
            f"## 5. 推播紅綠燈近 {bt.get('total_days', 0)} 日歷史回測與告警疲乏比較",
            "",
            f"- 回測區間：`{bt.get('start_date')}` ~ `{bt.get('end_date')}`（{bt.get('coverage_note')}）",
            "",
            "| 風控模式 | 紅燈佔比 | 黃燈佔比 | 綠燈佔比 | 紅燈隔日平均絕對報酬 | 紅燈日隔日劇烈波動(≥4%)率 | Mann-Whitney U (隔日波動 p) |",
            "|---|---:|---:|---:|---:|---:|---|",
        ])
        for label, item in (("平衡抗疲乏模式（預設）", bal), ("嚴格合規模式", st)):
            r_reg = item["regimes"]["red"]
            y_reg = item["regimes"]["yellow"]
            g_reg = item["regimes"]["green"]
            mw = item["mann_whitney"]
            avg_abs = f"{r_reg['avg_next_abs_return_pct']:.2f}%" if r_reg["avg_next_abs_return_pct"] is not None else "N/A"
            tail = f"{r_reg['tail_move_4pct_rate']:.1f}%" if r_reg["tail_move_4pct_rate"] is not None else "N/A"
            mw_p = f"p={mw['p_value_abs_return']:.4f}" if mw["p_value_abs_return"] is not None else "樣本不足"
            lines.append(
                f"| {label} | {r_reg['share_pct']:.1f}% ({r_reg['days']}天) | {y_reg['share_pct']:.1f}% ({y_reg['days']}天) | "
                f"{g_reg['share_pct']:.1f}% ({g_reg['days']}天) | {avg_abs} | {tail} | {mw_p} |"
            )
        lines.extend([
            "",
            f"- 平衡模式判讀：{bal['mann_whitney']['interpretation']}",
            f"- 嚴格模式疲乏診斷：{st['fatigue_note']}",
        ])

    # 6. Golden Set Sentiment Model Validation
    if sv:
        lines.extend([
            "",
            "## 6. 雙語情緒詞典驗證結果（Golden Set）",
            "",
            f"- 驗證集規模：**{sv['total']} 篇**（英文 + 台灣繁體中文，含否定詞與總經利率案例）",
            f"- 整體 Accuracy：**{sv['accuracy'] * 100:.1f}%**｜Macro-F1：**{sv['macro_f1']:.4f}**",
            "",
            "| 類別 | Precision | Recall | F1 | Support |",
            "|---|---:|---:|---:|---:|",
        ])
        for lbl in ("bullish", "neutral", "bearish"):
            c = sv["per_class"][lbl]
            lines.append(f"| `{lbl}` | {c['precision']:.3f} | {c['recall']:.3f} | {c['f1']:.3f} | {c['support']} |")

    lines.extend([
        "",
        "## 7. 當下內容選題與推播建議",
        "",
        f"- 風控模式：{gr_full['policy_label']}",
        f"- 燈號狀態：{gr_full['overall_label']}",
        f"- 主要話題：{pb['top_topic_focus']}",
        f"- 切角方向：{pb['recommended_angle']}",
        f"- 建議語氣：{pb['recommended_tone']}",
        f"- 優先通路：{pb['priority_channel']}",
        f"- 推播節奏：{pb['push_cadence']}",
        f"- 建議警語：{pb['compliance_disclaimer']}",
        "",
        "### 各主題台外媒「群組內部比重差」觀察（已消除 RSS 篇數上限偏差）",
        "",
    ])
    for opp in analytics["content_opportunities"]:
        lines.append(
            f"- **{opp['topic']}**（整體 SOV {opp['sov_pct']}%｜台媒 {opp['tw_share_pct']}% vs 外媒 {opp['global_share_pct']}%，差值 {opp['share_gap_pp']:+.1f} pp｜{opp['opportunity_type']}）：{opp['recommended_action']}"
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
