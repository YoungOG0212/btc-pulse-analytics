"""中英文關鍵字詞典情緒分數、子句邊界否定詞反轉與主題分類。"""

from __future__ import annotations

import re
from typing import Any

# Weighted bullish / bearish lexicons tailored to Bitcoin, crypto & macro news.
BULLISH_TERMS: dict[str, float] = {
    # English — price action, flows, adoption, corporate buys & dovish macro
    "surge": 0.75, "surges": 0.75, "surging": 0.75,
    "rally": 0.75, "rallies": 0.75, "rallying": 0.75,
    "bullish": 0.85, "breakout": 0.70, "breaks above": 0.70, "breaks key resistance": 0.75,
    "soar": 0.80, "soars": 0.80, "soaring": 0.80,
    "all-time high": 0.90, "all time high": 0.90, "ath": 0.75, "record high": 0.85,
    "inflow": 0.65, "inflows": 0.65, "draw": 0.35, "draws": 0.40,
    "adoption": 0.65, "approval": 0.70, "approved": 0.70, "approves": 0.70,
    "accumulate": 0.60, "accumulation": 0.65, "accumulates": 0.65,
    "purchase": 0.55, "purchases": 0.55, "acquires": 0.55, "acquired": 0.55,
    "rebound": 0.65, "rebounds": 0.65, "recovery": 0.60, "recovers": 0.60, "recovered": 0.60,
    "reclaim": 0.60, "reclaims": 0.60, "tops": 0.55, "bounces": 0.55, "bounce": 0.55,
    "holds steady": 0.50, "robust": 0.50, "revenue beat": 0.70, "beat": 0.45,
    "institutional": 0.35, "gains": 0.55, "gain": 0.45,
    "upside": 0.55, "optimism": 0.60, "optimistic": 0.60,
    "buying": 0.50, "milestone": 0.50, "growth": 0.45,
    "outperform": 0.65, "outperforms": 0.65, "upgrade": 0.40,
    "strong": 0.45, "jump": 0.65, "jumps": 0.65,
    "rise": 0.45, "rises": 0.45, "rising": 0.45, "climbs": 0.55, "climb": 0.50, "boost": 0.55, "boosts": 0.55,
    "rate cut": 0.70, "rate cuts": 0.70, "cuts rates": 0.70, "dovish": 0.65, "easing": 0.55,
    "strategic reserve": 0.70, "treasury": 0.25,
    "catalyst": 0.50, "greenlight": 0.65, "greenlights": 0.65, "backing": 0.40,
    "expands": 0.45, "expanding": 0.50, "expansion": 0.45, "secures": 0.40, "secured": 0.40,
    # Traditional Chinese
    "大漲": 0.80, "暴漲": 0.85, "飆升": 0.80, "飆漲": 0.80, "突破": 0.65,
    "新高": 0.85, "歷史新高": 0.90, "創新高": 0.85, "創高": 0.80,
    "看漲": 0.80, "看多": 0.75, "看好": 0.65, "多頭": 0.70, "牛市": 0.80,
    "反彈": 0.65, "回升": 0.55, "走揚": 0.65, "重返": 0.60, "重回": 0.60, "站上": 0.60, "站穩": 0.60, "穩守": 0.60, "收復": 0.60,
    "淨流入": 0.75, "流入": 0.55, "湧入": 0.65, "吸金": 0.70, "止血": 0.55, "掃貨": 0.70,
    "買進": 0.55, "購入": 0.60, "加碼": 0.60, "增持": 0.65, "囤幣": 0.50,
    "採用": 0.55, "獲批": 0.70, "批准": 0.70, "獲准": 0.65, "利多": 0.75, "樂觀": 0.60,
    "優於預期": 0.70, "成長": 0.45, "穩固": 0.50, "擴大": 0.45, "活躍": 0.45,
    "降息": 0.65, "鴿派": 0.65, "偏鴿": 0.60, "寬鬆": 0.55, "印鈔": 0.50,
    "強勢": 0.55, "機構進場": 0.75, "戰略儲備": 0.70, "走高": 0.55, "翻紅": 0.55, "上漲": 0.55,
    "催化劑": 0.55, "搶進": 0.55,
}

BEARISH_TERMS: dict[str, float] = {
    # English — crashes, outflows, hacks, outages, regulatory crackdowns & hawkish macro
    "crash": 0.85, "crashes": 0.85, "plunge": 0.80, "plunges": 0.80, "plummet": 0.85, "plummets": 0.85,
    "bearish": 0.85, "sell-off": 0.75, "selloff": 0.75, "sell pressure": 0.70, "selling pressure": 0.70,
    "sell-the-news": 0.65, "sold off": 0.75, "sale of": 0.60, "sells": 0.55,
    "liquidation": 0.70, "liquidations": 0.75, "liquidates": 0.75,
    "hack": 0.85, "hacks": 0.85, "hacked": 0.85, "breached": 0.80, "breach": 0.75, "drained": 0.80,
    "outage": 0.75, "halt": 0.65, "halted": 0.65,
    "exploit": 0.80, "exploited": 0.80, "scam": 0.85, "fraud": 0.85,
    "ban": 0.75, "banned": 0.75, "curbs": 0.65, "curb": 0.60, "restricts": 0.55, "restriction": 0.55,
    "lawsuit": 0.65, "sues": 0.70, "sec sues": 0.75, "crackdown": 0.75,
    "outflow": 0.65, "outflows": 0.65, "redemptions": 0.55, "bleeding": 0.70,
    "dump": 0.75, "dumps": 0.75, "empties": 0.75, "exits": 0.55, "unloads": 0.70,
    "drop": 0.55, "drops": 0.55, "fell": 0.55, "falls": 0.55, "falling": 0.55,
    "slides": 0.65, "slide": 0.60, "slump": 0.70, "slumps": 0.70,
    "tumble": 0.75, "tumbles": 0.75, "sinks": 0.70, "wipes out": 0.80, "wiped out": 0.80,
    "fear": 0.60, "fears": 0.60, "panic": 0.80, "capitulation": 0.75, "capitulate": 0.75,
    "stress": 0.55, "anxiety": 0.55, "concerns": 0.45,
    "warning": 0.55, "warns": 0.55, "warn": 0.55, "risk": 0.30, "hurt": 0.60, "hurts": 0.60,
    "decline": 0.55, "declines": 0.55, "loss": 0.55, "losses": 0.60,
    "bankrupt": 0.85, "bankruptcy": 0.85, "collapse": 0.85, "collapses": 0.85,
    "downside": 0.55, "recession": 0.65, "tariff": 0.45, "tariffs": 0.50,
    "inflation remains too high": 0.65, "hot inflation": 0.60, "hotter-than-expected inflation": 0.60,
    "rate hike": 0.70, "rate hikes": 0.70, "raises rates": 0.70, "raises interest rates": 0.75,
    "higher interest rates": 0.65, "further hikes": 0.70, "hawkish": 0.70, "tightening": 0.60, "tightens": 0.55,
    "theft": 0.80, "stolen": 0.80, "weak": 0.45, "weakness": 0.50,
    "attack": 0.55, "vulnerability": 0.55, "flaws": 0.50, "shut down": 0.60,
    # Traditional Chinese
    "暴跌": 0.85, "重挫": 0.80, "重跌": 0.80, "崩盤": 0.90, "崩跌": 0.85, "大跌": 0.80, "急跌": 0.80,
    "跌破": 0.65, "跌回": 0.55, "下跌": 0.55, "下挫": 0.65, "回落": 0.50, "回檔": 0.45, "走弱": 0.55,
    "看跌": 0.80, "看空": 0.75, "偏空": 0.70, "空頭": 0.70, "熊市": 0.80,
    "爆倉": 0.75, "爆雷": 0.85, "清算": 0.65, "投降": 0.75, "浮虧": 0.65, "虧損": 0.65,
    "淨流出": 0.75, "流出": 0.55, "失血": 0.70, "套現": 0.65, "清倉": 0.75, "出售": 0.55, "歸零": 0.80,
    "拋售": 0.75, "賣壓": 0.70, "獲利了結": 0.60, "利多出盡": 0.65,
    "駭客": 0.85, "遭駭": 0.85, "被盜": 0.80, "詐騙": 0.85, "盜竊": 0.80, "網攻": 0.65,
    "中斷": 0.70, "停機": 0.70, "關機": 0.60, "停產": 0.60, "疑慮": 0.50, "威脅": 0.55,
    "利空": 0.75, "恐慌": 0.75, "警告": 0.55, "警鐘": 0.65, "風險": 0.30, "危機": 0.65,
    "破產": 0.85, "監管打壓": 0.75, "起訴": 0.65, "罰款": 0.60, "禁用": 0.60, "禁令": 0.60,
    "失守": 0.65, "跳水": 0.75, "走低": 0.55, "承壓": 0.55, "再探": 0.55, "探底": 0.60,
    "關稅": 0.45, "通膨過高": 0.60, "升息": 0.65, "再升": 0.60, "鷹派": 0.70, "偏鷹": 0.65, "緊縮": 0.60,
}

# Negation / reversal cues (strictly bounded within the same clause—never crossing punctuation).
EN_NEGATION_BEFORE: tuple[str, ...] = (
    "not", "no", "never", "without", "avoid", "avoids", "avoiding",
    "defies", "defying", "shrugs off", "shrug off", "ignores", "ignoring",
    "fails to", "failed to", "despite", "ends", "ended",
)
EN_NEGATION_AFTER: tuple[str, ...] = (
    "overblown", "overstated", "fades", "fading", "eases", "subsides", "averted",
)
ZH_NEGATION_BEFORE: tuple[str, ...] = (
    "無懼", "不畏", "無視", "未見", "未能", "並非", "不是", "避免", "擺脫", "不再", "打破", "逆勢", "終結", "止住",
)
ZH_NEGATION_AFTER: tuple[str, ...] = (
    "反應過度", "過度誇大", "被過度誇大", "降溫", "緩解", "消退", "落空",
)

_CLAUSE_BREAK_RE = re.compile(r"[,;.:!?()\[\]—–，；。：！？》「」]")

TOPIC_RULES: list[tuple[str, list[str]]] = [
    (
        "ETF與機構資金",
        [
            "etf", "etfs", "blackrock", "ibit", "fidelity", "grayscale", "microstrategy", "strategy",
            "saylor", "institutional", "treasury", "wall street", "inflow", "inflows", "outflow", "outflows",
            "401(k)", "fund", "custody", "gamestop",
            "機構", "貝萊德", "富達", "微策略", "儲備", "淨流入", "淨流出", "華爾街", "託管", "基金", "持倉", "囤幣",
        ],
    ),
    (
        "總經與利率政策",
        [
            "fed", "fomc", "powell", "cpi", "inflation", "interest rate", "interest rates",
            "rate cut", "rate cuts", "rate hike", "rate hikes", "raises rates", "hawkish", "dovish",
            "tariff", "tariffs", "macro", "treasury yield", "dollar", "gold", "recession", "economy", "ecb",
            "聯準會", "鮑爾", "點陣圖", "降息", "升息", "通膨", "關稅", "總經", "美元", "黃金", "美債", "經濟", "鷹派", "鴿派",
        ],
    ),
    (
        "法規與合規監管",
        [
            "sec", "cftc", "regulation", "regulatory", "regulators", "lawsuit", "compliance", "policy",
            "congress", "senate", "bill", "tax", "license", "ban", "stablecoin bill", "mica", "cbdc", "broker-dealer",
            "監管", "金管會", "證監會", "法規", "合規", "法案", "稅務", "牌照", "起訴", "政策", "白宮", "參院", "眾院", "禁令",
        ],
    ),
    (
        "衍生品與市場波動",
        [
            "liquidation", "liquidations", "futures", "options", "funding rate", "open interest",
            "leverage", "short squeeze", "volatility", "perp", "perpetual", "whale", "derivative", "derivatives",
            "爆倉", "清算", "永續合約", "期貨合約", "期貨", "選擇權", "資金費率", "槓桿", "軋空", "巨鯨", "波動",
        ],
    ),
    (
        "技術與鏈上生態",
        [
            "mining", "miner", "miners", "hashrate", "hash rate", "halving", "lightning", "layer 2", "ordinals",
            "quantum", "post-quantum", "wallet", "node", "protocol", "upgrade", "hack", "hacks", "exploit",
            "security", "on-chain", "blockchain", "defi", "stablecoin", "stablecoins", "solidity", "testnet",
            "tokenized", "dlt", "outage",
            "挖礦", "礦工", "算力", "減半", "閃電網路", "鏈上", "錢包", "協議", "升級", "駭客", "資安",
            "穩定幣", "抗量子", "量子", "智能合約", "合約語言", "主網", "測試網", "公鏈",
        ],
    ),
    (
        "價格走勢與市場情緒",
        [
            "price", "rally", "surge", "plunge", "crash", "rebound", "reclaims", "consolidates",
            "all-time high", "ath", "bullish", "bearish", "bull", "bear", "support", "resistance",
            "fear", "greed", "capitulation", "sell-off", "selloff", "dump", "bottom",
            "價格", "行情", "走勢", "大漲", "大跌", "暴漲", "暴跌", "反彈", "重返", "重回", "跌破", "失守",
            "新高", "支撐", "壓力", "阻力", "多頭", "空頭", "牛市", "熊市", "恐慌", "貪婪", "投降", "落底", "震盪", "浮虧",
        ],
    ),
]

DEFAULT_TOPIC = "其他幣圈動態"

# Strict crypto / BTC / macro-crypto relevance terms used to filter out unrelated tech/AI news from RSS & HN.
CRYPTO_CORE_TERMS: tuple[str, ...] = (
    "bitcoin", "btc", "satoshi", "crypto", "cryptocurrency", "cryptocurrencies",
    "blockchain", "ethereum", "eth", "solana", "sol", "xrp", "ripple", "zcash", "defi", "web3",
    "stablecoin", "stablecoins", "usdt", "usdc", "tether", "cbdc", "digital euro", "digital dollar",
    "binance", "coinbase", "okx", "kraken", "bybit", "hyperliquid", "polymarket", "kalshi", "nexo", "ondo",
    "blackrock", "ibit", "microstrategy", "saylor", "etf", "etfs", "altcoin", "memecoin",
    "hashrate", "hash rate", "halving", "lightning network", "solidity", "tokenized", "dlt", "on-chain", "post-quantum",
    "比特幣", "中本聰", "加密貨幣", "虛擬貨幣", "幣圈", "區塊鏈", "以太坊", "以太幣",
    "數位資產", "穩定幣", "去中心化", "鏈上", "錢包", "交易所", "礦工", "挖礦", "囤幣", "抗量子",
    "幣安", "微策略", "貝萊德", "富達", "預測市場", "爆倉", "永續合約", "資金費率",
)

# Macro/regulatory terms that are relevant to BTC markets even when "bitcoin" isn't in the short title.
MACRO_CRYPTO_TERMS: tuple[str, ...] = (
    "fed", "fomc", "powell", "federal reserve", "interest rate", "interest rates", "rate cut", "rate hike",
    "raises rates", "sec", "cftc", "mica", "ecb",
    "聯準會", "鮑爾", "點陣圖", "升息", "降息", "金管會", "證監會",
)


def _find_term_span(text_lower: str, term: str) -> tuple[int, int] | None:
    """Return the first (start, end) character span where `term` matches."""
    if all(ord(ch) < 128 for ch in term):
        m = re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text_lower)
        return m.span() if m else None
    idx = text_lower.find(term)
    return (idx, idx + len(term)) if idx >= 0 else None


def _match_term(text_lower: str, term: str) -> bool:
    """Match English terms on word boundaries and CJK terms by substring."""
    return _find_term_span(text_lower, term) is not None


def _same_clause_before(text_lower: str, start: int, max_chars: int) -> str:
    chunk = text_lower[max(0, start - max_chars):start]
    parts = _CLAUSE_BREAK_RE.split(chunk)
    return parts[-1] if parts else ""


def _same_clause_after(text_lower: str, end: int, max_chars: int) -> str:
    chunk = text_lower[end:end + max_chars]
    parts = _CLAUSE_BREAK_RE.split(chunk)
    return parts[0] if parts else ""


def _is_negated(text_lower: str, start: int, end: int, is_ascii: bool) -> bool:
    """Check whether a matched sentiment term is locally negated within the same clause."""
    if is_ascii:
        before_clause = _same_clause_before(text_lower, start, 34)
        after_clause = _same_clause_after(text_lower, end, 28)
        before_tokens = re.findall(r"[a-z]+", before_clause)[-3:]
        after_tokens = re.findall(r"[a-z]+", after_clause)[:3]
        before_str = " ".join(before_tokens)
        after_str = " ".join(after_tokens)
        if any(re.search(rf"\b{re.escape(cue)}\b", before_str) for cue in EN_NEGATION_BEFORE):
            return True
        if any(re.search(rf"\b{re.escape(cue)}\b", after_str) for cue in EN_NEGATION_AFTER):
            return True
        return False

    before_slice = _same_clause_before(text_lower, start, 8)
    after_slice = _same_clause_after(text_lower, end, 8)
    if any(cue in before_slice for cue in ZH_NEGATION_BEFORE):
        return True
    if any(cue in after_slice for cue in ZH_NEGATION_AFTER):
        return True
    return False


def is_crypto_relevant(title: str, summary: str = "") -> bool:
    """Check whether a post is relevant to BTC / crypto / rate-policy markets."""
    combined = f"{title} {summary}".lower()
    if any(_match_term(combined, term) for term in CRYPTO_CORE_TERMS):
        return True
    title_lower = (title or "").lower()
    return any(_match_term(title_lower, term) for term in MACRO_CRYPTO_TERMS)


def _score_lexicon(
    title_l: str,
    summary_l: str,
    lexicon: dict[str, float],
    polarity: int,
    matched: list[str],
) -> tuple[float, float]:
    """Accumulate (bull_delta, bear_delta) longest-term-first with span masking to prevent CJK double-scoring."""
    bull_add = 0.0
    bear_add = 0.0
    prefix = "+" if polarity > 0 else "-"

    # Sort longest terms first and mask matched spans so e.g. "歷史新高" doesn't also score "新高".
    masked_title = title_l
    masked_summary = summary_l
    ordered_terms = sorted(lexicon.items(), key=lambda kv: len(kv[0]), reverse=True)

    for term, weight in ordered_terms:
        is_ascii = all(ord(ch) < 128 for ch in term)
        span = _find_term_span(masked_title, term)
        if span is not None:
            mult = 1.5
            negated = _is_negated(title_l, span[0], span[1], is_ascii)
            masked_title = masked_title[:span[0]] + (" " * (span[1] - span[0])) + masked_title[span[1]:]
        else:
            span = _find_term_span(masked_summary, term)
            if span is None:
                continue
            mult = 0.8
            negated = _is_negated(summary_l, span[0], span[1], is_ascii)
            masked_summary = masked_summary[:span[0]] + (" " * (span[1] - span[0])) + masked_summary[span[1]:]

        effective_weight = weight * mult
        if negated:
            flipped = effective_weight * 0.7
            if polarity > 0:
                bear_add += flipped
            else:
                bull_add += flipped
            matched.append(f"!{prefix}{term}")
        else:
            if polarity > 0:
                bull_add += effective_weight
            else:
                bear_add += effective_weight
            matched.append(f"{prefix}{term}")

    return bull_add, bear_add


def analyze_post(title: str, summary: str = "") -> dict[str, Any]:
    """Compute sentiment_score (-1..1), sentiment_label, primary_topic, and matched keywords."""
    title_l = (title or "").lower()
    summary_l = (summary or "").lower()

    matched: list[str] = []
    b1, r1 = _score_lexicon(title_l, summary_l, BULLISH_TERMS, +1, matched)
    b2, r2 = _score_lexicon(title_l, summary_l, BEARISH_TERMS, -1, matched)
    bull_score = b1 + b2
    bear_score = r1 + r2

    total_signal = bull_score + bear_score
    if total_signal == 0.0:
        score = 0.0
    else:
        raw = (bull_score - bear_score) / (total_signal + 0.6)
        score = max(-1.0, min(1.0, round(raw, 4)))

    if score >= 0.12:
        label = "bullish"
    elif score <= -0.12:
        label = "bearish"
    else:
        label = "neutral"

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

    unique_matched = list(dict.fromkeys(matched))[:6]

    return {
        "sentiment_score": score,
        "sentiment_label": label,
        "primary_topic": best_topic,
        "matched_keywords": ", ".join(unique_matched),
    }
