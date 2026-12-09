-- 以近 7 日滾動視窗統計各主題聲量佔比、平均情緒與「群組內部主題佔比差（Within-group SOV%）」
-- 註：因台媒 RSS 每次回傳篇數上限與外媒不同，採各群組內部百分比比較以消除分母抽樣偏差。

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
topic_agg AS (
    SELECT
        primary_topic,
        COUNT(*) AS post_count,
        ROUND(AVG(sentiment_score), 4) AS avg_sentiment,
        ROUND(AVG(ABS(sentiment_score)), 4) AS sentiment_intensity,
        SUM(CASE WHEN sentiment_label = 'bullish' THEN 1 ELSE 0 END) AS bullish_count,
        SUM(CASE WHEN sentiment_label = 'bearish' THEN 1 ELSE 0 END) AS bearish_count,
        SUM(CASE WHEN channel_group = '台灣繁中媒體' THEN 1 ELSE 0 END) AS tw_media_count,
        SUM(CASE WHEN channel_group = '國際加密媒體' THEN 1 ELSE 0 END) AS global_media_count,
        SUM(CASE WHEN channel_group = '科技社群討論' THEN 1 ELSE 0 END) AS community_count
    FROM recent_posts
    GROUP BY primary_topic
),
topic_shares AS (
    SELECT
        primary_topic,
        post_count,
        ROUND(100.0 * post_count / NULLIF(SUM(post_count) OVER (), 0), 1) AS sov_pct,
        avg_sentiment,
        sentiment_intensity,
        bullish_count,
        bearish_count,
        tw_media_count,
        global_media_count,
        community_count,
        ROUND(
            100.0 * tw_media_count / NULLIF(SUM(tw_media_count) OVER (), 0),
            1
        ) AS tw_share_pct,
        ROUND(
            100.0 * (global_media_count + community_count)
            / NULLIF(SUM(global_media_count + community_count) OVER (), 0),
            1
        ) AS global_share_pct
    FROM topic_agg
)
SELECT
    primary_topic,
    post_count,
    sov_pct,
    avg_sentiment,
    sentiment_intensity,
    bullish_count,
    bearish_count,
    tw_media_count,
    global_media_count,
    community_count,
    COALESCE(tw_share_pct, 0.0) AS tw_share_pct,
    COALESCE(global_share_pct, 0.0) AS global_share_pct,
    ROUND(COALESCE(global_share_pct, 0.0) - COALESCE(tw_share_pct, 0.0), 1) AS share_gap_pp,
    CASE
        WHEN COALESCE(tw_share_pct, 0.0) > 0
        THEN ROUND(COALESCE(global_share_pct, 0.0) / tw_share_pct, 2)
        ELSE NULL
    END AS relative_lift
FROM topic_shares
ORDER BY post_count DESC;
