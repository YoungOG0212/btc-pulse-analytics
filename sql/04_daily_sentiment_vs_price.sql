-- 依日期對齊近 180 天已收盤日線價格、恐慌指數、合約資金費率與媒體情緒分數

WITH closed_daily_price AS (
    SELECT
        open_date,
        open_time,
        close,
        volume,
        ROUND(100.0 * (high - low) / NULLIF(open, 0), 3) AS intraday_range_pct,
        LAG(close) OVER (ORDER BY open_time) AS prev_close,
        LEAD(close) OVER (ORDER BY open_time) AS next_close
    FROM klines
    WHERE interval = '1d'
      AND (open_time + 86400000) <= CAST(strftime('%s', 'now') AS INTEGER) * 1000
),
daily_funding AS (
    SELECT
        funding_date,
        ROUND(AVG(funding_rate) * 100.0, 5) AS avg_funding_rate_pct,
        COUNT(*) AS funding_samples
    FROM funding_rates
    GROUP BY funding_date
),
daily_media AS (
    SELECT
        published_date,
        COUNT(*) AS media_post_count,
        ROUND(AVG(sentiment_score), 4) AS avg_media_sentiment
    FROM media_posts
    GROUP BY published_date
)
SELECT
    p.open_date AS record_date,
    ROUND(p.close, 2) AS btc_close_usd,
    ROUND(100.0 * (p.close - p.prev_close) / NULLIF(p.prev_close, 0), 3) AS daily_return_pct,
    ROUND(100.0 * (p.next_close - p.close) / NULLIF(p.close, 0), 3) AS next_day_return_pct,
    p.intraday_range_pct,
    ROUND(p.volume, 2) AS btc_volume,
    fg.value AS fear_greed_value,
    fg.classification AS fear_greed_label,
    f.avg_funding_rate_pct,
    COALESCE(m.media_post_count, 0) AS media_post_count,
    m.avg_media_sentiment
FROM closed_daily_price p
LEFT JOIN fear_greed fg ON p.open_date = fg.record_date
LEFT JOIN daily_funding f ON p.open_date = f.funding_date
LEFT JOIN daily_media m ON p.open_date = m.published_date
WHERE p.prev_close IS NOT NULL
ORDER BY p.open_date DESC
LIMIT 180;
