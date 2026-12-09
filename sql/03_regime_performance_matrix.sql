-- 依 Fear & Greed 五個區間統計 BTC 當日報酬、隔日報酬、隔日勝率與日內振幅
-- 僅採計已收盤的完整 UTC 日 K（排除尚未走完的當日 K 棒），並標註低樣本（n < 10）區間

WITH closed_daily_price AS (
    SELECT
        open_date,
        open,
        high,
        low,
        close,
        volume,
        LAG(close) OVER (ORDER BY open_time) AS prev_close,
        LEAD(close) OVER (ORDER BY open_time) AS next_close
    FROM klines
    WHERE interval = '1d'
      AND (open_time + 86400000) <= CAST(strftime('%s', 'now') AS INTEGER) * 1000
),
daily_returns AS (
    SELECT
        p.open_date,
        p.close,
        ROUND(100.0 * (p.close - p.prev_close) / NULLIF(p.prev_close, 0), 3) AS daily_return_pct,
        ROUND(100.0 * (p.next_close - p.close) / NULLIF(p.close, 0), 3) AS next_day_return_pct,
        ROUND(100.0 * (p.high - p.low) / NULLIF(p.open, 0), 3) AS intraday_range_pct,
        fg.value AS fg_value,
        CASE
            WHEN fg.value <= 24 THEN '1. 極度恐慌 (0-24)'
            WHEN fg.value <= 44 THEN '2. 恐慌 (25-44)'
            WHEN fg.value <= 55 THEN '3. 中性 (45-55)'
            WHEN fg.value <= 74 THEN '4. 貪婪 (56-74)'
            ELSE '5. 極度貪婪 (75-100)'
        END AS sentiment_regime
    FROM closed_daily_price p
    INNER JOIN fear_greed fg ON p.open_date = fg.record_date
    WHERE p.prev_close IS NOT NULL
)
SELECT
    sentiment_regime,
    COUNT(*) AS sample_days,
    CASE WHEN COUNT(*) < 10 THEN 1 ELSE 0 END AS low_sample_flag,
    ROUND(AVG(fg_value), 1) AS avg_fg_index,
    ROUND(AVG(daily_return_pct), 3) AS avg_daily_return_pct,
    ROUND(AVG(next_day_return_pct), 3) AS avg_next_day_return_pct,
    ROUND(AVG(intraday_range_pct), 3) AS avg_intraday_range_pct,
    ROUND(
        100.0 * SUM(CASE WHEN next_day_return_pct > 0 THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN next_day_return_pct IS NOT NULL THEN 1 ELSE 0 END), 0),
        1
    ) AS next_day_win_rate_pct
FROM daily_returns
GROUP BY sentiment_regime
ORDER BY sentiment_regime ASC;
