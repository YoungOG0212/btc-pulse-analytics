-- 以近 7 日滾動視窗比較台灣媒體、國際媒體與科技社群的篇數、聲量佔比跟情緒分佈

WITH window_bounds AS (
    SELECT
        date(MAX(published_date), '-6 days') AS start_date,
        MAX(published_date) AS end_date
    FROM media_posts
    WHERE published_date <= date('now')
),
recent_posts AS (
    SELECT m.*
    FROM media_posts m
    CROSS JOIN window_bounds w
    WHERE m.published_date BETWEEN w.start_date AND w.end_date
),
channel_stats AS (
    SELECT
        channel_group,
        source,
        language,
        COUNT(*) AS post_count,
        ROUND(AVG(sentiment_score), 4) AS avg_sentiment,
        SUM(CASE WHEN sentiment_label = 'bullish' THEN 1 ELSE 0 END) AS bullish_count,
        SUM(CASE WHEN sentiment_label = 'neutral' THEN 1 ELSE 0 END) AS neutral_count,
        SUM(CASE WHEN sentiment_label = 'bearish' THEN 1 ELSE 0 END) AS bearish_count,
        ROUND(
            100.0 * SUM(CASE WHEN sentiment_label = 'bullish' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0),
            1
        ) AS bullish_pct,
        ROUND(
            100.0 * SUM(CASE WHEN sentiment_label = 'bearish' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0),
            1
        ) AS bearish_pct,
        MAX(published_at) AS latest_post_at
    FROM recent_posts
    GROUP BY channel_group, source, language
),
totals AS (
    SELECT SUM(post_count) AS total_posts FROM channel_stats
)
SELECT
    c.channel_group,
    c.source,
    c.language,
    c.post_count,
    ROUND(100.0 * c.post_count / NULLIF(t.total_posts, 0), 1) AS share_of_voice_pct,
    c.avg_sentiment,
    c.bullish_count,
    c.neutral_count,
    c.bearish_count,
    c.bullish_pct,
    c.bearish_pct,
    c.latest_post_at
FROM channel_stats c
CROSS JOIN totals t
ORDER BY c.post_count DESC, c.avg_sentiment DESC;
