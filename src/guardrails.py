"""推播時機與風險提醒紅綠燈規則、雙風控模式與 180 天歷史回測（純公式判定，無黑箱打分）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from scipy import stats

from src.indicators import compute_realized_volatility_pct, compute_rsi

DEFAULT_THRESHOLDS: dict[str, float] = {
    "rsi_overbought": 70.0,
    "rsi_oversold": 30.0,
    "fg_greed_red": 75.0,
    "fg_fear_red": 24.0,
    "funding_yellow_pct": 0.015,  # 0.015% per 8h (~16% annualized)
    "funding_red_pct": 0.035,     # 0.035% per 8h (~38% annualized)
    "media_divergence_yellow": 0.25,
    "volatility_yellow_pct": 3.5,
    "volatility_red_pct": 5.5,
}

POLICY_MODES: dict[str, str] = {
    "balanced": "平衡抗疲乏模式（至少 2 項紅燈才啟動紅燈警戒，單項紅燈升為黃燈提醒）",
    "strict": "嚴格合規模式（任 1 項亮紅燈即啟動整體紅燈警戒）",
}

DEFAULT_POLICY_MODE = "balanced"


def validate_policy_mode(policy_mode: Any = None) -> str:
    """Validate and normalize guardrail aggregation policy mode."""
    if policy_mode is None or policy_mode == "":
        return DEFAULT_POLICY_MODE
    if not isinstance(policy_mode, str):
        raise ValueError("policy_mode 必須為字串：balanced（平衡模式）或 strict（嚴格模式）。")
    mode = policy_mode.strip().lower()
    if mode not in POLICY_MODES:
        raise ValueError("policy_mode 僅支援 balanced（平衡模式）或 strict（嚴格模式）。")
    return mode


def validate_thresholds(raw: dict[str, Any] | None = None) -> dict[str, float]:
    """Merge user-supplied thresholds with defaults and validate logical bounds."""
    merged = dict(DEFAULT_THRESHOLDS)
    if raw:
        for key in DEFAULT_THRESHOLDS:
            if key in raw and raw[key] not in (None, ""):
                try:
                    merged[key] = float(raw[key])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"門檻參數 {key} 必須為有效數字。") from exc

    if not (5 <= merged["rsi_oversold"] < merged["rsi_overbought"] <= 95):
        raise ValueError("RSI 超賣門檻必須小於超買門檻（範圍 5 ~ 95）。")
    if not (1 <= merged["fg_fear_red"] < merged["fg_greed_red"] <= 99):
        raise ValueError("恐慌門檻必須小於貪婪門檻（範圍 1 ~ 99）。")
    if not (0 < merged["funding_yellow_pct"] < merged["funding_red_pct"]):
        raise ValueError("資金費率黃燈門檻必須大於 0 且小於紅燈門檻。")
    if not (0 < merged["volatility_yellow_pct"] < merged["volatility_red_pct"]):
        raise ValueError("波動度黃燈門檻必須大於 0 且小於紅燈門檻。")
    if not (0.05 <= merged["media_divergence_yellow"] <= 1.5):
        raise ValueError("台外媒情緒落差門檻需介於 0.05 ~ 1.5。")

    return merged


def _evaluate_core_market_statuses(
    rsi: float | None,
    fear_greed_value: int | None,
    funding_rate_pct: float | None,
    vol: float | None,
    cfg: dict[str, float],
) -> dict[str, str]:
    """Compute individual green/yellow/red statuses for the 4 historically backtestable market rules."""
    # 1. RSI
    if rsi is None:
        rsi_st = "yellow"
    elif rsi >= cfg["rsi_overbought"] or rsi <= cfg["rsi_oversold"]:
        rsi_st = "red"
    elif rsi >= cfg["rsi_overbought"] - 7 or rsi <= cfg["rsi_oversold"] + 7:
        rsi_st = "yellow"
    else:
        rsi_st = "green"

    # 2. Fear & Greed
    if fear_greed_value is None:
        fg_st = "yellow"
    elif fear_greed_value >= cfg["fg_greed_red"] or fear_greed_value <= cfg["fg_fear_red"]:
        fg_st = "red"
    elif fear_greed_value >= cfg["fg_greed_red"] - 12 or fear_greed_value <= cfg["fg_fear_red"] + 12:
        fg_st = "yellow"
    else:
        fg_st = "green"

    # 3. Funding Rate
    if funding_rate_pct is None:
        fr_st = "green"  # In historical backtest before funding history starts, avoid false yellow noise
    else:
        abs_fr = abs(funding_rate_pct)
        if abs_fr >= cfg["funding_red_pct"]:
            fr_st = "red"
        elif abs_fr >= cfg["funding_yellow_pct"]:
            fr_st = "yellow"
        else:
            fr_st = "green"

    # 4. 14d Realized Volatility
    if vol is None:
        vol_st = "yellow"
    elif vol >= cfg["volatility_red_pct"]:
        vol_st = "red"
    elif vol >= cfg["volatility_yellow_pct"]:
        vol_st = "yellow"
    else:
        vol_st = "green"

    return {
        "rsi": rsi_st,
        "fg": fg_st,
        "funding": fr_st,
        "volatility": vol_st,
    }


def _aggregate_status(red_count: int, yellow_count: int, policy_mode: str) -> str:
    """Resolve overall green/yellow/red status under strict or balanced policy."""
    if policy_mode == "strict":
        if red_count >= 1:
            return "red"
        return "yellow" if yellow_count >= 1 else "green"

    # Balanced anti-fatigue policy: >=2 red checks for Red; 1 red check escalates to Yellow.
    if red_count >= 2:
        return "red"
    if red_count == 1 or yellow_count >= 1:
        return "yellow"
    return "green"


def evaluate_marketing_guardrails(
    technical_summary: dict[str, Any],
    fear_greed_value: int | None,
    funding_rate_pct: float | None,
    tw_avg_sentiment: float | None,
    global_avg_sentiment: float | None,
    top_topic: str = "價格走勢與市場情緒",
    thresholds: dict[str, Any] | None = None,
    policy_mode: str | None = None,
) -> dict[str, Any]:
    """Deterministically evaluate market heat and content marketing push-timing guardrails."""
    cfg = validate_thresholds(thresholds)
    mode = validate_policy_mode(policy_mode)
    checks: list[dict[str, Any]] = []

    # Rule 1: RSI Momentum Extreme
    rsi = technical_summary.get("rsi14")
    if rsi is None:
        rsi_status = "yellow"
        rsi_msg = "RSI 暖身資料不足，建議保守觀察。"
    elif rsi >= cfg["rsi_overbought"]:
        rsi_status = "red"
        rsi_msg = f"RSI(14) 達 {rsi:.1f} 進入超買過熱區，禁止追高促銷話術，應改推風險控管與分批紀律內容。"
    elif rsi <= cfg["rsi_oversold"]:
        rsi_status = "red"
        rsi_msg = f"RSI(14) 降至 {rsi:.1f} 進入超賣恐慌區，切忌盲目喊抄底，建議推出情緒安撫與歷史回測衛教。"
    elif rsi >= cfg["rsi_overbought"] - 7 or rsi <= cfg["rsi_oversold"] + 7:
        rsi_status = "yellow"
        rsi_msg = f"RSI(14) 為 {rsi:.1f} 逼近邊界，推播內容需附帶明確波動提醒。"
    else:
        rsi_status = "green"
        rsi_msg = f"RSI(14) 為 {rsi:.1f} 位於健康動能區間，適合常規趨勢與知識型內容。"
    checks.append({
        "id": "rsi_momentum",
        "name": "技術動能過熱度（RSI 14）",
        "status": rsi_status,
        "current_value": f"{rsi:.1f}" if rsi is not None else "N/A",
        "threshold_text": f"安全區 {cfg['rsi_oversold']:g} ~ {cfg['rsi_overbought']:g}",
        "explanation": rsi_msg,
    })

    # Rule 2: Fear & Greed Sentiment Extreme
    if fear_greed_value is None:
        fg_status = "yellow"
        fg_msg = "缺少最新 Fear & Greed 指數，暫以黃燈提示。"
    elif fear_greed_value >= cfg["fg_greed_red"]:
        fg_status = "red"
        fg_msg = f"恐慌貪婪指數 {fear_greed_value} 達極度貪婪警戒，市場 FOMO 高漲，必須啟用合規冷靜警語。"
    elif fear_greed_value <= cfg["fg_fear_red"]:
        fg_status = "red"
        fg_msg = f"恐慌貪婪指數 {fear_greed_value} 落入極度恐慌，社群焦慮偏高，建議以客觀數據解讀取代刺激性標題。"
    elif fear_greed_value >= cfg["fg_greed_red"] - 12 or fear_greed_value <= cfg["fg_fear_red"] + 12:
        fg_status = "yellow"
        fg_msg = f"恐慌貪婪指數 {fear_greed_value} 偏離中性，建議控管推播頻率並平衡多空觀點。"
    else:
        fg_status = "green"
        fg_msg = f"恐慌貪婪指數 {fear_greed_value} 屬理性區間，受眾接受深度分析內容的意願最佳。"
    checks.append({
        "id": "fear_greed_extreme",
        "name": "市場情緒極端值（Fear & Greed）",
        "status": fg_status,
        "current_value": str(fear_greed_value) if fear_greed_value is not None else "N/A",
        "threshold_text": f"紅燈 <= {cfg['fg_fear_red']:g} 或 >= {cfg['fg_greed_red']:g}",
        "explanation": fg_msg,
    })

    # Rule 3: Perpetual Funding Rate Leverage Heat
    if funding_rate_pct is None:
        fr_status = "yellow"
        fr_msg = "尚無資金費率紀錄。"
    else:
        abs_fr = abs(funding_rate_pct)
        if abs_fr >= cfg["funding_red_pct"]:
            fr_status = "red"
            side = "多方槓桿過熱" if funding_rate_pct > 0 else "空方擠壓加劇"
            fr_msg = f"合約資金費率 {funding_rate_pct:+.4f}%（{side}），短線插針清算風險高，應優先發送波動警示。"
        elif abs_fr >= cfg["funding_yellow_pct"]:
            fr_status = "yellow"
            fr_msg = f"合約資金費率 {funding_rate_pct:+.4f}% 略微偏高，衍生品槓桿升溫，建議補充風險教育切角。"
        else:
            fr_status = "green"
            fr_msg = f"合約資金費率 {funding_rate_pct:+.4f}% 維持健康水位，無明顯槓桿擁擠。"
    checks.append({
        "id": "funding_leverage",
        "name": "衍生品槓桿熱度（Funding Rate）",
        "status": fr_status,
        "current_value": f"{funding_rate_pct:+.4f}%" if funding_rate_pct is not None else "N/A",
        "threshold_text": f"黃燈 >= ±{cfg['funding_yellow_pct']:g}%｜紅燈 >= ±{cfg['funding_red_pct']:g}%",
        "explanation": fr_msg,
    })

    # Rule 4: Cross-Channel Media Sentiment Divergence (TW vs Global, rolling 7d)
    if tw_avg_sentiment is None or global_avg_sentiment is None:
        div_val = None
        div_status = "yellow"
        div_msg = "近 7 日台媒或國際媒體樣本不足，暫無法比對跨區情緒落差。"
    else:
        div_val = round(abs(tw_avg_sentiment - global_avg_sentiment), 3)
        if div_val >= cfg["media_divergence_yellow"] * 1.6:
            div_status = "red"
            div_msg = f"近 7 日台媒({tw_avg_sentiment:+.2f})與外媒({global_avg_sentiment:+.2f})情緒落差達 {div_val:.2f}，資訊極度分化，亟需「跨區觀點對照懶人包」澄清雜訊。"
        elif div_val >= cfg["media_divergence_yellow"]:
            div_status = "yellow"
            div_msg = f"近 7 日台媒({tw_avg_sentiment:+.2f})與外媒({global_avg_sentiment:+.2f})出現 {div_val:.2f} 情緒分歧，是絕佳的差異化深度選題切入點。"
        else:
            div_status = "green"
            div_msg = f"近 7 日台媒({tw_avg_sentiment:+.2f})與外媒({global_avg_sentiment:+.2f})敘事一致（落差 {div_val:.2f}），跨通路訊息同步度高。"
    checks.append({
        "id": "media_divergence",
        "name": "跨通路輿情分歧度（台媒 vs 外媒・近 7 日）",
        "status": div_status,
        "current_value": f"{div_val:.2f}" if div_val is not None else "N/A",
        "threshold_text": f"黃燈 >= {cfg['media_divergence_yellow']:g}｜紅燈 >= {cfg['media_divergence_yellow']*1.6:.2f}",
        "explanation": div_msg,
    })

    # Rule 5: Realized Volatility Check
    vol = technical_summary.get("volatility_14_pct")
    if vol is None:
        vol_status = "yellow"
        vol_msg = "波動度樣本不足。"
    elif vol >= cfg["volatility_red_pct"]:
        vol_status = "red"
        vol_msg = f"近 14 期已實現波動度達 {vol:.2f}%，處於劇烈震盪，建議提高快訊即時性並強制加註風險警語。"
    elif vol >= cfg["volatility_yellow_pct"]:
        vol_status = "yellow"
        vol_msg = f"近 14 期波動度 {vol:.2f}% 偏高，適合切入關鍵支撐／壓力位階解析。"
    else:
        vol_status = "green"
        vol_msg = f"近 14 期波動度 {vol:.2f}% 溫和，適合深度研究報告與長尾 SEO／EDM 溝通。"
    checks.append({
        "id": "realized_volatility",
        "name": "短期價格波動率（14 期標準差）",
        "status": vol_status,
        "current_value": f"{vol:.2f}%" if vol is not None else "N/A",
        "threshold_text": f"黃燈 >= {cfg['volatility_yellow_pct']:g}%｜紅燈 >= {cfg['volatility_red_pct']:g}%",
        "explanation": vol_msg,
    })

    red_count = sum(1 for c in checks if c["status"] == "red")
    yellow_count = sum(1 for c in checks if c["status"] == "yellow")
    overall_status = _aggregate_status(red_count, yellow_count, mode)

    if overall_status == "red":
        overall_label = "紅燈警戒｜建議啟動冷卻模式並加註風險警語"
        playbook = {
            "recommended_angle": f"從「{top_topic}」切入，整理目前關鍵位階與波動風險，避免單邊看多或看空說法。",
            "recommended_tone": "客觀冷靜、帶數據來源、優先交代風險（不用追高或保證獲利字眼）",
            "priority_channel": "長文專欄 / App 風險提醒 / 深度週報（先減少高頻促銷推播）",
            "push_cadence": "每天最多 1 次，聚焦重大位階與風險提醒",
            "compliance_disclaimer": "【強制警語】加密資產價格波動大，本內容僅為公開行情與媒體資料整理，不構成投資建議或獲利保證，請依自身風險承受度評估。",
            "top_topic_focus": top_topic,
        }
    elif overall_status == "yellow":
        overall_label = "黃燈提醒｜波動或單一極端訊號升溫，建議改採平衡觀點"
        playbook = {
            "recommended_angle": f"鎖定近期熱門議題「{top_topic}」，搭配 200 EMA 與斐波那契 {technical_summary.get('fib_zone', '關鍵區間')} 整理多空兩邊論點。",
            "recommended_tone": "中立平衡、正反論點並陳，提醒留意倉位與波動紀律",
            "priority_channel": "社群重點圖卡 + LINE / EDM 週報摘要",
            "push_cadence": "每 48 小時 1 次主題推播，避免受眾疲勞",
            "compliance_disclaimer": "【建議警語】近期市場波動較大，技術指標與新聞情緒僅供觀察參考，操作前請留意風險控管。",
            "top_topic_focus": top_topic,
        }
    else:
        overall_status = "green"
        overall_label = "綠燈正常｜適合常規趨勢整理與教育型內容"
        playbook = {
            "recommended_angle": f"以「{top_topic}」為主軸做趨勢整理與基礎觀念解說，帶入技術位階和台外媒對照。",
            "recommended_tone": "清楚平實、有數據依據，方便讀者收藏與分享",
            "priority_channel": "常規全通路排程（文章 → 社群摘要 → EDM 週報）",
            "push_cadence": "照原訂內容行事曆發送並追蹤點閱與完讀表現",
            "compliance_disclaimer": "【標準警語】本資料整理自公開市場與媒體來源，僅供研究交流使用，非投資建議。",
            "top_topic_focus": top_topic,
        }

    return {
        "policy_mode": mode,
        "policy_label": POLICY_MODES[mode],
        "overall_status": overall_status,
        "overall_label": overall_label,
        "red_count": red_count,
        "yellow_count": yellow_count,
        "green_count": len(checks) - red_count - yellow_count,
        "thresholds": cfg,
        "checks": checks,
        "marketing_playbook": playbook,
    }


def _summarize_backtest_mode(
    records: list[dict[str, Any]],
    mode: str,
) -> dict[str, Any]:
    """Summarize trigger distribution and next-day risk metrics for one policy mode."""
    total = len(records)
    buckets: dict[str, list[dict[str, Any]]] = {"red": [], "yellow": [], "green": []}
    for rec in records:
        st = _aggregate_status(rec["red_count"], rec["yellow_count"], mode)
        buckets[st].append(rec)

    def _bucket_stats(items: list[dict[str, Any]]) -> dict[str, Any]:
        days = len(items)
        with_next = [r for r in items if r["next_abs_ret"] is not None]
        n_next = len(with_next)
        return {
            "days": days,
            "share_pct": round(100.0 * days / total, 1) if total else 0.0,
            "eval_days": n_next,
            "avg_next_abs_return_pct": round(sum(r["next_abs_ret"] for r in with_next) / n_next, 3) if n_next else None,
            "avg_next_return_pct": round(sum(r["next_ret"] for r in with_next) / n_next, 3) if n_next else None,
            "avg_next_range_pct": round(sum(r["next_range"] for r in with_next) / n_next, 3) if n_next else None,
            "tail_move_4pct_rate": round(
                100.0 * sum(1 for r in with_next if r["next_abs_ret"] >= 4.0) / n_next, 1
            ) if n_next else None,
        }

    regimes = {k: _bucket_stats(buckets[k]) for k in ("red", "yellow", "green")}

    # Mann-Whitney U test: does Red day precede significantly higher next-day |return| and intraday range?
    red_abs = [r["next_abs_ret"] for r in buckets["red"] if r["next_abs_ret"] is not None]
    non_red_abs = [
        r["next_abs_ret"]
        for k in ("yellow", "green")
        for r in buckets[k]
        if r["next_abs_ret"] is not None
    ]
    red_rng = [r["next_range"] for r in buckets["red"] if r["next_range"] is not None]
    non_red_rng = [
        r["next_range"]
        for k in ("yellow", "green")
        for r in buckets[k]
        if r["next_range"] is not None
    ]

    if len(red_abs) >= 5 and len(non_red_abs) >= 5:
        u_ret, p_ret = stats.mannwhitneyu(red_abs, non_red_abs, alternative="greater")
        u_rng, p_rng = stats.mannwhitneyu(red_rng, non_red_rng, alternative="greater")
        p_ret_val = round(float(p_ret), 4)
        p_rng_val = round(float(p_rng), 4)
        sig_ret = bool(p_ret_val < 0.05)
        sig_rng = bool(p_rng_val < 0.05)
        red_avg = regimes["red"]["avg_next_abs_return_pct"]
        non_red_avg = round(sum(non_red_abs) / len(non_red_abs), 3)
        if sig_ret or sig_rng:
            mw_interp = (
                f"紅燈日隔日平均絕對波動 {red_avg:.2f}%（非紅燈日 {non_red_avg:.2f}%），"
                f"探索性單尾 Mann-Whitney U 檢定 p={p_ret_val:.4f}（日內振幅 p={p_rng_val:.4f}）。"
                f"註：金融日報酬具波動群聚與序列自相關，此 p 值供探索性佐證，實務建議同步看效果量倍率（約 {red_avg / max(non_red_avg, 0.01):.1f}x）。"
            )
        else:
            mw_interp = (
                f"紅燈日隔日平均絕對波動 {red_avg:.2f}%（非紅燈日 {non_red_avg:.2f}%），"
                f"單尾 Mann-Whitney U 未達 95% 顯著（p={p_ret_val:.4f}），建議微調門檻或搭配趨勢位階判讀。"
            )
        mw_result = {
            "n_red": len(red_abs),
            "n_non_red": len(non_red_abs),
            "u_stat_abs_return": round(float(u_ret), 1),
            "p_value_abs_return": p_ret_val,
            "significant_abs_return": sig_ret,
            "u_stat_range": round(float(u_rng), 1),
            "p_value_range": p_rng_val,
            "significant_range": sig_rng,
            "non_red_avg_abs_return_pct": non_red_avg,
            "interpretation": mw_interp,
        }
    else:
        mw_result = {
            "n_red": len(red_abs),
            "n_non_red": len(non_red_abs),
            "u_stat_abs_return": None,
            "p_value_abs_return": None,
            "significant_abs_return": False,
            "u_stat_range": None,
            "p_value_range": None,
            "significant_range": False,
            "non_red_avg_abs_return_pct": None,
            "interpretation": f"紅燈（n={len(red_abs)}）或非紅燈（n={len(non_red_abs)}）樣本少於 5 天，暫無法執行 Mann-Whitney U 檢定。",
        }

    red_pct = regimes["red"]["share_pct"]
    if red_pct >= 30.0:
        fatigue_level = "high"
        fatigue_note = f"紅燈觸發率達 {red_pct:.1f}%，實務行銷團隊容易產生告警疲乏，建議改用平衡模式或放寬門檻。"
    elif red_pct >= 18.0:
        fatigue_level = "moderate"
        fatigue_note = f"紅燈觸發率 {red_pct:.1f}%，屬中度警戒頻率，適合高合規標準團隊。"
    else:
        fatigue_level = "healthy"
        fatigue_note = f"紅燈觸發率 {red_pct:.1f}%，警戒訊號具稀缺性與辨識度，較不易引發告警疲乏。"

    return {
        "policy_mode": mode,
        "policy_label": POLICY_MODES[mode],
        "total_days": total,
        "regimes": regimes,
        "mann_whitney": mw_result,
        "fatigue_level": fatigue_level,
        "fatigue_note": fatigue_note,
    }


def backtest_guardrails(
    klines_1d: list[dict[str, Any]],
    fg_by_date: dict[str, int],
    funding_by_date: dict[str, float],
    thresholds: dict[str, Any] | None = None,
    policy_mode: str | None = None,
    max_days: int = 180,
) -> dict[str, Any]:
    """Backtest guardrail policy across up to `max_days` closed daily candles."""
    cfg = validate_thresholds(thresholds)
    mode = validate_policy_mode(policy_mode)

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    closed = [k for k in klines_1d if int(k["open_time"]) + 86_400_000 <= now_ms]
    if not closed:
        closed = list(klines_1d)

    closes = [float(k["close"]) for k in closed]
    rsi_series = compute_rsi(closes, 14)

    records: list[dict[str, Any]] = []
    for i, k in enumerate(closed):
        d = k["open_date"]
        if d not in fg_by_date:
            continue
        vol = compute_realized_volatility_pct(closes[: i + 1], 14)
        fr_pct = funding_by_date.get(d)
        statuses = _evaluate_core_market_statuses(
            rsi=rsi_series[i],
            fear_greed_value=fg_by_date[d],
            funding_rate_pct=fr_pct,
            vol=vol,
            cfg=cfg,
        )
        red_cnt = sum(1 for v in statuses.values() if v == "red")
        yellow_cnt = sum(1 for v in statuses.values() if v == "yellow")

        next_ret = None
        next_abs_ret = None
        next_range = None
        if i + 1 < len(closed):
            nxt = closed[i + 1]
            c_now = float(k["close"])
            c_nxt = float(nxt["close"])
            o_nxt = float(nxt["open"])
            if c_now > 0:
                next_ret = ((c_nxt - c_now) / c_now) * 100.0
                next_abs_ret = abs(next_ret)
            if o_nxt > 0:
                next_range = ((float(nxt["high"]) - float(nxt["low"])) / o_nxt) * 100.0

        records.append({
            "date": d,
            "red_count": red_cnt,
            "yellow_count": yellow_cnt,
            "next_ret": next_ret,
            "next_abs_ret": next_abs_ret,
            "next_range": next_range,
        })

    window = records[-max_days:]
    balanced_summary = _summarize_backtest_mode(window, "balanced")
    strict_summary = _summarize_backtest_mode(window, "strict")
    active = balanced_summary if mode == "balanced" else strict_summary

    return {
        "active_mode": mode,
        "start_date": window[0]["date"] if window else None,
        "end_date": window[-1]["date"] if window else None,
        "total_days": len(window),
        "coverage_note": (
            f"歷史回測覆蓋近 {len(window)} 個已收盤日 K，採用 4 項可長期回溯之市場訊號"
            "（RSI 14、Fear & Greed、永續資金費率、14 期波動度）；"
            "台外媒情緒分歧因 RSS 僅保留近期文章不納入歷史回測。"
        ),
        "active": active,
        "comparison": {
            "balanced": balanced_summary,
            "strict": strict_summary,
        },
    }
