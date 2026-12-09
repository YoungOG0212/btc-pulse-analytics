-- 統計六大主題的聲量佔比、平均情緒與台／外媒覆蓋差異

WITH topic_agg AS (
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
    FROM media_posts
    GROUP BY primary_topic
)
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
    community_count
FROM topic_agg
ORDER BY post_count DESC;
