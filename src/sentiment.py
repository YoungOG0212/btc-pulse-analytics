"""中英文關鍵字詞典情緒分數與主題分類。"""

from __future__ import annotations

import re
from typing import Any

# Weighted bullish / bearish lexicons tailored to Bitcoin & digital finance news.
BULLISH_TERMS: dict[str, float] = {
    # English
    "surge": 0.75, "surges": 0.75, "rally": 0.75, "rallies": 0.75, "bullish": 0.85,
    "breakout": 0.70, "soar": 0.80, "soars": 0.80, "all-time high": 0.90, "ath": 0.75,
    "inflow": 0.65, "inflows": 0.65, "adoption": 0.65, "approval": 0.70, "approved": 0.70,
    "accumulate": 0.60, "accumulation": 0.65, "rebound": 0.60, "recovery": 0.60,
    "institutional": 0.45, "record high": 0.85, "gains": 0.55, "gain": 0.45,
    "upside": 0.55, "optimism": 0.60, "buy": 0.40, "buying": 0.50, "milestone": 0.55,
    "growth": 0.45, "outperform": 0.65, "upgrade": 0.50, "strong": 0.40, "jump": 0.65,
    "jumps": 0.65, "rise": 0.45, "rises": 0.45, "climbs": 0.55, "boost": 0.55,
    "rate cut": 0.65, "easing": 0.50, "treasury": 0.40, "reserve": 0.40,
    # Traditional Chinese
    "大漲": 0.80, "暴漲": 0.85, "飆升": 0.80, "突破": 0.65, "新高": 0.85, "歷史新高": 0.90,
    "看漲": 0.80, "多頭": 0.70, "牛市": 0.80, "反彈": 0.60, "回升": 0.55, "淨流入": 0.70,
    "流入": 0.55, "買進": 0.50, "加碼": 0.60, "增持": 0.65, "採用": 0.55, "獲批": 0.70,
    "利多": 0.75, "樂觀": 0.60, "降息": 0.60, "強勢": 0.55, "創高": 0.80, "吸金": 0.65,
    "機構進場": 0.75, "戰略儲備": 0.65, "走高": 0.55, "翻紅": 0.55, "上漲": 0.55,
}

BEARISH_TERMS: dict[str, float] = {
    # English
    "crash": 0.85, "plunge": 0.80, "plunges": 0.80, "bearish": 0.85, "sell-off": 0.75,
    "selloff": 0.75, "liquidation": 0.70, "liquidations": 0.75, "hack": 0.85, "hacked": 0.85,
    "exploit": 0.80, "scam": 0.85, "fraud": 0.85, "ban": 0.75, "lawsuit": 0.65,
    "outflow": 0.65, "outflows": 0.65, "dump": 0.75, "drop": 0.55, "drops": 0.55,
    "falls": 0.55, "slump": 0.70, "tumble": 0.75, "fear": 0.60, "panic": 0.80,
    "warning": 0.55, "risk": 0.35, "decline": 0.55, "loss": 0.55, "losses": 0.60,
    "bankrupt": 0.85, "bankruptcy": 0.85, "collapse": 0.85, "crackdown": 0.70,
    "downside": 0.55, "recession": 0.65, "tariff": 0.45, "inflation": 0.40,
    "sec sues": 0.75, "theft": 0.80, "stolen": 0.80, "weak": 0.45, "sinks": 0.70,
    # Traditional Chinese
    "暴跌": 0.85, "重挫": 0.80, "崩盤": 0.90, "大跌": 0.80, "跌破": 0.65, "下跌": 0.55,
    "看跌": 0.80, "空頭": 0.70, "熊市": 0.80, "爆倉": 0.75, "清算": 0.65, "淨流出": 0.70,
    "流出": 0.55, "拋售": 0.75, "賣壓": 0.65, "駭客": 0.85, "遭駭": 0.85, "詐騙": 0.85,
    "盜竊": 0.80, "利空": 0.75, "恐慌": 0.75, "警告": 0.55, "風險": 0.35, "破產": 0.85,
    "監管打壓": 0.75, "起訴": 0.65, "罰款": 0.60, "失守": 0.65, "跳水": 0.75, "走低": 0.55,
    "承壓": 0.50, "關稅": 0.45, "通膨": 0.40, "升息": 0.60,
}

TOPIC_RULES: list[tuple[str, list[str]]] = [
    (
        "ETF與機構資金",
        [
            "etf", "blackrock", "ibit", "fidelity", "grayscale", "microstrategy", "strategy",
            "saylor", "institutional", "treasury", "wall street", "inflow", "outflow", "fund",
            "機構", "貝萊德", "微策略", "儲備", "淨流入", "淨流出", "華爾街", "託管", "基金",
        ],
    ),
    (
        "總經與利率政策",
        [
            "fed", "fomc", "powell", "cpi", "inflation", "interest rate", "rate cut", "tariff",
            "macro", "treasury yield", "dollar", "gold", "recession", "economy", "trump",
            "聯準會", "鮑爾", "降息", "升息", "通膨", "關稅", "總經", "美元", "黃金", "美債", "經濟",
        ],
    ),
    (
        "法規與合規監管",
        [
            "sec", "cftc", "regulation", "regulatory", "lawsuit", "compliance", "policy",
            "congress", "senate", "bill", "tax", "license", "ban", "stablecoin bill", "mica",
            "監管", "金管會", "法規", "合規", "法案", "稅務", "牌照", "起訴", "政策", "白宮",
        ],
    ),
    (
        "衍生品與市場波動",
        [
            "liquidation", "liquidations", "futures", "options", "funding rate", "open interest",
            "leverage", "short squeeze", "volatility", "perp", "whale", "derivative",
            "爆倉", "清算", "合約", "期貨", "選擇權", "資金費率", "槓桿", "軋空", "巨鯨", "波動",
        ],
    ),
    (
        "技術與鏈上生態",
        [
            "mining", "miner", "hashrate", "halving", "lightning", "layer 2", "ordinals",
            "quantum", "wallet", "node", "protocol", "upgrade", "hack", "exploit", "security",
            "on-chain", "blockchain", "ai", "defi", "stablecoin",
            "挖礦", "礦工", "算力", "減半", "閃電網路", "鏈上", "錢包", "協議", "升級", "駭客", "資安", "穩定幣",
        ],
    ),
]

DEFAULT_TOPIC = "價格走勢與市場情緒"

BTC_RELEVANCE_TERMS: tuple[str, ...] = (
    "bitcoin", "btc", "satoshi", "比特幣", "加密貨幣", "幣圈", "crypto", "etf", "區塊鏈",
    "數位資產", "穩定幣", "聯準會", "fed", "sec", "binance", "coinbase", "ethereum", "eth",
)


def _match_term(text_lower: str, term: str) -> bool:
    """Match English terms on word boundaries and CJK terms by substring."""
    if all(ord(ch) < 128 for ch in term):
        return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text_lower) is not None
    return term in text_lower


def is_crypto_relevant(title: str, summary: str = "") -> bool:
    """Check whether a post is relevant to BTC / crypto markets."""
    combined = f"{title} {summary}".lower()
    return any(_match_term(combined, term) for term in BTC_RELEVANCE_TERMS)


def analyze_post(title: str, summary: str = "") -> dict[str, Any]:
    """Compute sentiment_score (-1..1), sentiment_label, primary_topic, and matched keywords."""
    title_l = (title or "").lower()
    summary_l = (summary or "").lower()

    bull_score = 0.0
    bear_score = 0.0
    matched: list[str] = []

    # 標題權重設 1.5x，摘要 0.8x，避免長摘要蓋過標題方向
    for term, weight in BULLISH_TERMS.items():
        if _match_term(title_l, term):
            bull_score += weight * 1.5
            matched.append(f"+{term}")
        elif _match_term(summary_l, term):
            bull_score += weight * 0.8
            matched.append(f"+{term}")

    for term, weight in BEARISH_TERMS.items():
        if _match_term(title_l, term):
            bear_score += weight * 1.5
            matched.append(f"-{term}")
        elif _match_term(summary_l, term):
            bear_score += weight * 0.8
            matched.append(f"-{term}")

    total_signal = bull_score + bear_score
    if total_signal == 0.0:
        score = 0.0
    else:
        # 壓縮到 [-1.0, 1.0]，單一關鍵字不會直接打滿
        raw = (bull_score - bear_score) / (total_signal + 0.6)
        score = max(-1.0, min(1.0, round(raw, 4)))

    if score >= 0.12:
        label = "bullish"
    elif score <= -0.12:
        label = "bearish"
    else:
        label = "neutral"

    # Topic classification (title hits count 2, summary hits count 1)
    best_topic = DEFAULT_TOPIC
    best_hits = 0
    for topic_name, keywords in TOPIC_RULES:
        hits = 0
        for kw in keywords:
            if _match_term(title_l, kw):
                hits += 2
            elif _match_term(summary_l, kw):
                hits += 1
        if hits > best_hits:
            best_hits = hits
            best_topic = topic_name

    # Deduplicate matched keywords preserving order (max 6)
    unique_matched = list(dict.fromkeys(matched))[:6]

    return {
        "sentiment_score": score,
        "sentiment_label": label,
        "primary_topic": best_topic,
        "matched_keywords": ", ".join(unique_matched),
    }
