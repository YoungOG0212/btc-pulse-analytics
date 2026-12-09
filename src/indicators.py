"""技術指標計算：200 EMA、MACD(12,26,9)、RSI(14)、斐波那契 0~1。"""

from __future__ import annotations

import math
from typing import Any

FIB_RATIOS: tuple[float, ...] = (0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0)


def compute_ema(values: list[float], period: int) -> list[float | None]:
    """Compute EMA seeded with initial SMA of the first `period` values."""
    n = len(values)
    if period <= 0:
        raise ValueError("EMA period must be > 0")
    result: list[float | None] = [None] * n
    if n < period:
        return result

    sma = sum(values[:period]) / period
    result[period - 1] = round(sma, 2)
    alpha = 2.0 / (period + 1)
    ema = sma
    for i in range(period, n):
        ema = values[i] * alpha + ema * (1.0 - alpha)
        result[i] = round(ema, 2)
    return result


def compute_macd(
    closes: list[float],
    fast: int = 12,
    slow: int = 26,
    signal_period: int = 9,
) -> dict[str, list[float | None]]:
    """Compute standard MACD(12, 26, 9)."""
    n = len(closes)
    ema_fast = compute_ema(closes, fast)
    ema_slow = compute_ema(closes, slow)
    macd_line: list[float | None] = [None] * n
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            macd_line[i] = round(ema_fast[i] - ema_slow[i], 2)

    valid_indices = [i for i, v in enumerate(macd_line) if v is not None]
    valid_values = [macd_line[i] for i in valid_indices if macd_line[i] is not None]
    signal_valid = compute_ema(valid_values, signal_period)

    signal_line: list[float | None] = [None] * n
    histogram: list[float | None] = [None] * n
    for idx, sig in zip(valid_indices, signal_valid):
        signal_line[idx] = sig
        if sig is not None and macd_line[idx] is not None:
            histogram[idx] = round(macd_line[idx] - sig, 2)

    return {
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
    }


def compute_rsi(closes: list[float], period: int = 14) -> list[float | None]:
    """Compute Wilder-smoothed RSI(14)."""
    n = len(closes)
    result: list[float | None] = [None] * n
    if n <= period:
        return result

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _to_rsi(ag: float, al: float) -> float:
        if al == 0.0:
            return 100.0 if ag > 0.0 else 50.0
        rs = ag / al
        return round(100.0 - (100.0 / (1.0 + rs)), 2)

    result[period] = _to_rsi(avg_gain, avg_loss)
    for i in range(period + 1, n):
        delta = closes[i] - closes[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result[i] = _to_rsi(avg_gain, avg_loss)

    return result


def compute_fibonacci(
    candles: list[dict[str, Any]],
    mode: str = "auto",
    lookback: int = 100,
    manual_start: float | None = None,
    manual_end: float | None = None,
) -> dict[str, Any]:
    """Compute Fibonacci 0~1 levels (strictly 0, 0.236, 0.382, 0.5, 0.618, 0.786, 1).

    In auto mode: find highest high and lowest low in the last `lookback` candles.
    The chronologically earlier extreme is anchor 0 (start), the later extreme is anchor 1 (end).
    """
    if not candles:
        return {"mode": mode, "levels": [], "error": "無 K 線資料可計算斐波那契"}

    if mode == "manual":
        if manual_start is None or manual_end is None:
            raise ValueError("手動模式需提供起點價與終點價。")
        if manual_start <= 0 or manual_end <= 0:
            raise ValueError("斐波那契起點與終點價格必須大於 0。")
        if manual_start == manual_end:
            raise ValueError("斐波那契起點與終點價格不可相等。")
        start_price = float(manual_start)
        end_price = float(manual_end)
        start_time = candles[max(0, len(candles) - min(lookback, len(candles)))]["open_time"]
        end_time = candles[-1]["open_time"]
        direction = "uptrend" if end_price > start_price else "downtrend"
    else:
        window_size = max(10, min(lookback, len(candles)))
        window = candles[-window_size:]
        high_idx = max(range(len(window)), key=lambda i: window[i]["high"])
        low_idx = min(range(len(window)), key=lambda i: window[i]["low"])

        if low_idx <= high_idx:
            start_price = float(window[low_idx]["low"])
            end_price = float(window[high_idx]["high"])
            start_time = window[low_idx]["open_time"]
            end_time = window[high_idx]["open_time"]
            direction = "uptrend"
        else:
            start_price = float(window[high_idx]["high"])
            end_price = float(window[low_idx]["low"])
            start_time = window[high_idx]["open_time"]
            end_time = window[low_idx]["open_time"]
            direction = "downtrend"

    span = end_price - start_price
    levels = [
        {
            "ratio": ratio,
            "label": f"{ratio:g}",
            "price": round(start_price + span * ratio, 2),
        }
        for ratio in FIB_RATIOS
    ]

    latest_close = float(candles[-1]["close"])
    current_ratio = round((latest_close - start_price) / span, 3) if span != 0 else 0.5

    if current_ratio < 0:
        zone = "低於 0 起點區間"
    elif current_ratio <= 0.382:
        zone = "0 ~ 0.382 深度回測區"
    elif current_ratio <= 0.618:
        zone = "0.382 ~ 0.618 黃金分割區"
    elif current_ratio <= 1.0:
        zone = "0.618 ~ 1.0 強勢延伸區"
    else:
        zone = "突破 1.0 終點區間"

    return {
        "mode": mode,
        "lookback": lookback,
        "direction": direction,
        "start_price": round(start_price, 2),
        "end_price": round(end_price, 2),
        "start_time": start_time,
        "end_time": end_time,
        "current_ratio": current_ratio,
        "zone": zone,
        "levels": levels,
    }


def compute_realized_volatility_pct(closes: list[float], window: int = 14) -> float | None:
    """Compute sample standard deviation of recent log returns (%)."""
    if len(closes) <= window:
        return None
    recent = closes[-(window + 1):]
    rets = [
        math.log(recent[i] / recent[i - 1])
        for i in range(1, len(recent))
        if recent[i - 1] > 0 and recent[i] > 0
    ]
    if len(rets) < 2:
        return None
    mean_r = sum(rets) / len(rets)
    variance = sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1)
    return round(math.sqrt(variance) * 100.0, 2)


def build_technical_package(
    candles: list[dict[str, Any]],
    fib_mode: str = "auto",
    fib_lookback: int = 100,
    fib_start: float | None = None,
    fib_end: float | None = None,
) -> dict[str, Any]:
    """Compute all indicators and return chart series + latest technical summary."""
    if not candles:
        return {"candles": [], "fibonacci": {}, "summary": {}}

    closes = [float(c["close"]) for c in candles]
    ema200 = compute_ema(closes, 200)
    macd_data = compute_macd(closes, 12, 26, 9)
    rsi14 = compute_rsi(closes, 14)
    fib = compute_fibonacci(
        candles,
        mode=fib_mode,
        lookback=fib_lookback,
        manual_start=fib_start,
        manual_end=fib_end,
    )

    enriched: list[dict[str, Any]] = []
    for i, c in enumerate(candles):
        enriched.append({
            "open_time": c["open_time"],
            "open_date": c["open_date"],
            "open": round(float(c["open"]), 2),
            "high": round(float(c["high"]), 2),
            "low": round(float(c["low"]), 2),
            "close": round(float(c["close"]), 2),
            "volume": round(float(c["volume"]), 2),
            "ema200": ema200[i],
            "macd": macd_data["macd"][i],
            "macd_signal": macd_data["signal"][i],
            "macd_hist": macd_data["histogram"][i],
            "rsi14": rsi14[i],
        })

    latest = enriched[-1]
    prev = enriched[-2] if len(enriched) >= 2 else latest
    change_pct = round(((latest["close"] - prev["close"]) / prev["close"]) * 100.0, 2) if prev["close"] else 0.0

    ema_val = latest["ema200"]
    price_vs_ema200_pct = (
        round(((latest["close"] - ema_val) / ema_val) * 100.0, 2)
        if ema_val is not None and ema_val > 0
        else None
    )
    if price_vs_ema200_pct is None:
        trend_regime = "資料暖身中"
    elif price_vs_ema200_pct >= 2.0:
        trend_regime = "多頭趨勢（站穩 200 EMA 之上）"
    elif price_vs_ema200_pct <= -2.0:
        trend_regime = "空頭趨勢（位於 200 EMA 之下）"
    else:
        trend_regime = "均線糾結震盪（貼近 200 EMA）"

    macd_hist = latest["macd_hist"]
    macd_state = (
        "多方動能擴張" if macd_hist is not None and macd_hist > 0
        else "空方動能主導" if macd_hist is not None and macd_hist < 0
        else "動能中性"
    )

    summary = {
        "latest_close": latest["close"],
        "latest_open_time": latest["open_time"],
        "latest_open_date": latest["open_date"],
        "bar_change_pct": change_pct,
        "ema200": ema_val,
        "price_vs_ema200_pct": price_vs_ema200_pct,
        "trend_regime": trend_regime,
        "rsi14": latest["rsi14"],
        "macd": latest["macd"],
        "macd_signal": latest["macd_signal"],
        "macd_hist": macd_hist,
        "macd_state": macd_state,
        "volatility_14_pct": compute_realized_volatility_pct(closes, 14),
        "fib_zone": fib.get("zone"),
        "fib_current_ratio": fib.get("current_ratio"),
    }

    return {
        "candles": enriched,
        "fibonacci": fib,
        "summary": summary,
    }
