# BTC 技術面與公開輿情分析筆記

- 產出時間：2026-12-09 20:30 UTC
- 資料來源：Binance 現貨 K 線與永續合約資金費率、Alternative.me Fear & Greed、動區動趨、鏈新聞、區塊客、Cointelegraph、Decrypt、NewsBTC、Hacker News

## 1. 目前盤面與情緒快照

| 指標 | 最新數值 | 備註 |
|---|---|---|
| BTC 日線收盤價 | $49,915.29 USDT (+5.47%) | 空頭趨勢（位於 200 EMA 之下） |
| 200 EMA | $71737.77（乖離 -30.42%） | 斐波那契：0.618 ~ 1.0 強勢延伸區 |
| RSI (14) / MACD | 33.13 / 空方動能主導 | 14 期波動度：5.82% |
| Fear & Greed | 5（Extreme Fear） | 日期：2026-12-09 |
| 永續合約資金費率 | -0.00124% / 8h | 正值為多方付費、負值為空方付費 |
| 媒體輿情統計 | 共 132 篇，均分 -0.043 | 台媒 -0.0251 vs 外媒 -0.0685 |
| 推播紅綠燈狀態 | **紅燈警戒｜建議啟動冷卻模式並加註風險警語** | 紅 2 / 黃 1 / 綠 2 |

## 2. 各媒體與社群聲量比較

| 群組 | 來源 | 語系 | 篇數 | 佔比 (SOV) | 平均情緒 | 偏多% | 偏空% |
|---|---|---|---:|---:|---:|---:|---:|
| 科技社群討論 | HackerNews | en | 32 | 24.2% | -0.004 | 3.1% | 3.1% |
| 國際加密媒體 | Cointelegraph | en | 30 | 22.7% | -0.043 | 13.3% | 20.0% |
| 國際加密媒體 | Decrypt | en | 30 | 22.7% | -0.143 | 10.0% | 33.3% |
| 國際加密媒體 | NewsBTC | en | 10 | 7.6% | +0.079 | 40.0% | 10.0% |
| 台灣繁中媒體 | Blockcast | zh-TW | 10 | 7.6% | +0.031 | 30.0% | 20.0% |
| 台灣繁中媒體 | ABMedia | zh-TW | 10 | 7.6% | -0.037 | 10.0% | 20.0% |
| 台灣繁中媒體 | BlockTempo | zh-TW | 10 | 7.6% | -0.069 | 20.0% | 30.0% |

## 3. 恐慌貪婪區間 × BTC 歷史報酬表現

| 情緒區間 | 天數 | 平均 F&G | 平均當日報酬 | 平均隔日報酬 | 平均日內振幅 | 隔日上漲勝率 |
|---|---:|---:|---:|---:|---:|---:|
| 1. 極度恐慌 (0-24) | 55 | 14.9 | -0.479% | -0.519% | 4.990% | 48.1% |
| 2. 恐慌 (25-44) | 52 | 28.8 | -0.136% | -0.078% | 2.241% | 51.9% |
| 3. 中性 (45-55) | 15 | 51.2 | +0.073% | +0.498% | 3.042% | 46.7% |
| 4. 貪婪 (56-74) | 57 | 67.5 | +0.251% | +0.119% | 3.074% | 50.9% |
| 5. 極度貪婪 (75-100) | 1 | 78.0 | -0.475% | -2.101% | 1.851% | 0.0% |

## 4. 相關性統計檢定（Pearson / Spearman）

| 檢定項目 | 樣本數 n | Pearson r (p) | Spearman ρ (p) | 判讀 |
|---|---:|---:|---:|---|
| Fear & Greed 指數 vs BTC 當日報酬率 | 90 | +0.145 (p=0.172) | +0.030 (p=0.779) | 未達 95% 統計顯著水準（n=90，Spearman ρ=+0.030, p=0.779），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。 |
| Fear & Greed 指數 vs BTC 隔日報酬率（領先性檢定） | 89 | +0.152 (p=0.156) | +0.057 (p=0.596) | 未達 95% 統計顯著水準（n=89，Spearman ρ=+0.057, p=0.596），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。 |
| 合約資金費率 vs BTC 日內振幅（波動度） | 67 | -0.224 (p=0.069) | -0.318 (p=0.009) | 達統計顯著水準（p < 0.05，n=67），呈現中度負相關（Spearman ρ=-0.318）。 |
| 合約資金費率 vs BTC 當日報酬率 | 67 | +0.000 (p=0.998) | +0.061 (p=0.622) | 未達 95% 統計顯著水準（n=67，Spearman ρ=+0.061, p=0.622），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。 |
| 即時媒體輿情分數 vs BTC 當日報酬率 | 5 | +0.174 (p=0.780) | +0.500 (p=0.391) | 未達 95% 統計顯著水準（n=5，Spearman ρ=+0.500, p=0.391），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。 |

## 5. 當下內容選題與推播建議

- 燈號狀態：紅燈警戒｜建議啟動冷卻模式並加註風險警語
- 主要話題：技術與鏈上生態
- 切角方向：從「技術與鏈上生態」切入，整理目前關鍵位階與波動風險，避免單邊看多或看空說法。
- 建議語氣：客觀冷靜、帶數據來源、優先交代風險（不用追高或保證獲利字眼）
- 優先通路：長文專欄 / App 風險提醒 / 深度週報（先減少高頻促銷推播）
- 推播節奏：每天最多 1 次，聚焦重大位階與風險提醒
- 建議警語：【強制警語】加密資產價格波動大，本內容僅為公開行情與媒體資料整理，不構成投資建議或獲利保證，請依自身風險承受度評估。

### 各主題台外媒分布觀察

- **技術與鏈上生態**（SOV 38.6%｜外媒討論熱、台媒篇數較少）：外媒與社群對「技術與鏈上生態」已有 42 篇，台灣媒體目前僅 9 篇，可優先整理中文重點摘要補齊資訊差。
- **價格走勢與市場情緒**（SOV 29.5%｜外媒討論熱、台媒篇數較少）：外媒與社群對「價格走勢與市場情緒」已有 35 篇，台灣媒體目前僅 4 篇，可優先整理中文重點摘要補齊資訊差。
- **總經與利率政策**（SOV 15.9%｜多空觀點拉鋸）：「總經與利率政策」佔總聲量 15.9%、正反立場接近（-0.03），適合整理雙方核心論點做成對照表。
- **ETF與機構資金**（SOV 8.3%｜外媒討論熱、台媒篇數較少）：外媒與社群對「ETF與機構資金」已有 8 篇，台灣媒體目前僅 3 篇，可優先整理中文重點摘要補齊資訊差。
- **法規與合規監管**（SOV 5.3%｜外媒討論熱、台媒篇數較少）：外媒與社群對「法規與合規監管」已有 6 篇，台灣媒體目前僅 1 篇，可優先整理中文重點摘要補齊資訊差。
- **衍生品與市場波動**（SOV 2.3%｜多空觀點拉鋸）：「衍生品與市場波動」佔總聲量 2.3%、正反立場接近（-0.12），適合整理雙方核心論點做成對照表。

### 近期文章樣本（前 8 篇）

- `[Decrypt]` `[技術與鏈上生態]`（+0.00）[Solana Recruits Coinbase, Mastercard and Stripe for a 60-Member Quantum Defense Squad](https://decrypt.co/384921/solana-coinbase-mastercard-stripe-quantum-defense-squad)
- `[ABMedia]` `[技術與鏈上生態]`（+0.00）[Meta Muse 無預警上架台灣！使用攻略、兌換邀請碼免費領 10 億 Token](https://abmedia.io/meta-muse-taiwan-launch-guide)
- `[BlockTempo]` `[總經與利率政策]`（-0.79）[Fed 點陣圖偏鷹》美股三大指數盤中下跌，比特幣跌回 5 萬美元下方、以太坊失守 1,500 美元](https://www.blocktempo.com/fomc-market-reaction-stocks-down-bitcoin-below-50k-eth-2026-12/)
- `[Decrypt]` `[技術與鏈上生態]`（+0.00）[Coinbase, Ripple and a16z Among 83 Crypto Firms Pledging Post-Quantum Roadmaps](https://decrypt.co/384906/coinbase-ripple-and-a16z-among-83-crypto-firms-pledging-post-quantum-roadmaps)
- `[BlockTempo]` `[價格走勢與市場情緒]`（+0.00）[Anthropic 替 Claude 加上 Explore 頁面：同事分享的成品，可以直接做成自己的版本](https://www.blocktempo.com/claude-explore-artifacts-share-make-your-own-version-2026/)
- `[BlockTempo]` `[總經與利率政策]`（-0.60）[聯準會全票升息 1 碼至 4%–4.25%！點陣圖示明年利率中位數 4.6%](https://www.blocktempo.com/fed-unanimous-25bps-hike-4-425-dot-plot-4-6-2026-12/)
- `[Decrypt]` `[總經與利率政策]`（+0.00）[Fed Raises Interest Rates by 25 Basis Points as Bitcoin Again Trades Above $50K](https://decrypt.co/384918/fed-raises-interest-rates-25-basis-points-bitcoin-price)
- `[Cointelegraph]` `[總經與利率政策]`（+0.00）[Fed raises rates by 25 basis points, projects further hikes in 2027](https://cointelegraph.com/news/fed-raises-interest-rates-25-basis-points-crypto-investors-eye-2027-outlook?utm_source=rss_feed&utm_medium=rss&utm_campaign=rss_partner_inbound)
