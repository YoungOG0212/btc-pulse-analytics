# BTC 技術面與公開輿情分析筆記

- 產出時間：2026-12-09 23:35 UTC
- 媒體輿情滾動視窗：近 7 日（`2026-12-03` ~ `2026-12-09`，共 117 篇已過濾加密／總經相關文章）
- 資料來源：Binance 公開現貨 K 線（`data-api.binance.vision`）與永續合約資金費率（OKX 備援）、Alternative.me Fear & Greed、動區動趨、鏈新聞、區塊客、Cointelegraph、Decrypt、NewsBTC、Hacker News

## 1. 目前盤面與情緒快照

| 指標 | 最新數值 | 備註 |
|---|---|---|
| BTC 日線收盤價 | $50,405.70 USDT (+6.50%) | 空頭趨勢（位於 200 EMA 之下） |
| 200 EMA | $71742.65（乖離 -29.74%） | 斐波那契：0.618 ~ 1.0 強勢延伸區 |
| RSI (14) / MACD | 34.42 / 空方動能主導 | 14 期波動度：5.92% |
| Fear & Greed | 5（Extreme Fear） | 日期：2026-12-09 |
| 永續合約資金費率 | -0.00124% / 8h | 正值為多方付費、負值為空方付費 |
| 媒體輿情統計（近 7 日） | 共 117 篇，均分 -0.135 | 台媒 -0.2335 vs 外媒 -0.1392 |
| 推播紅綠燈狀態（balanced） | **紅燈警戒｜建議啟動冷卻模式並加註風險警語** | 紅 2 / 黃 1 / 綠 2 |

## 2. 各媒體與社群聲量比較（近 7 日滾動視窗）

| 群組 | 來源 | 語系 | 篇數 | 佔比 (SOV) | 平均情緒 | 偏多% | 偏空% |
|---|---|---|---:|---:|---:|---:|---:|
| 科技社群討論 | HackerNews | en | 32 | 27.4% | -0.051 | 3.1% | 9.4% |
| 國際加密媒體 | Cointelegraph | en | 27 | 23.1% | -0.126 | 25.9% | 33.3% |
| 國際加密媒體 | Decrypt | en | 24 | 20.5% | -0.221 | 16.7% | 50.0% |
| 國際加密媒體 | NewsBTC | en | 10 | 8.5% | +0.021 | 40.0% | 30.0% |
| 台灣繁中媒體 | BlockTempo | zh-TW | 10 | 8.5% | -0.191 | 10.0% | 40.0% |
| 台灣繁中媒體 | Blockcast | zh-TW | 10 | 8.5% | -0.249 | 10.0% | 50.0% |
| 台灣繁中媒體 | ABMedia | zh-TW | 4 | 3.4% | -0.300 | 0.0% | 50.0% |

## 3. 恐慌貪婪區間 × BTC 歷史報酬表現（僅已收盤日 K）

| 情緒區間 | 天數 | 樣本標記 | 平均 F&G | 平均當日報酬 | 平均隔日報酬 | 平均日內振幅 | 隔日上漲勝率 |
|---|---:|---|---:|---:|---:|---:|---:|
| 1. 極度恐慌 (0-24) | 54 | 正常 | 15.1 | -0.589% | -0.632% | 4.916% | 47.2% |
| 2. 恐慌 (25-44) | 52 | 正常 | 28.8 | -0.136% | -0.078% | 2.241% | 51.9% |
| 3. 中性 (45-55) | 15 | 正常 | 51.2 | +0.073% | +0.498% | 3.042% | 46.7% |
| 4. 貪婪 (56-74) | 57 | 正常 | 67.5 | +0.251% | +0.119% | 3.074% | 50.9% |
| 5. 極度貪婪 (75-100) | 1 | ⚠ 低樣本 (n<10) | 78.0 | -0.475% | -2.101% | 1.851% | 0.0% |

## 4. 相關性統計檢定（Spearman 為主 + Holm-Bonferroni 校正，最低樣本 n ≥ 14）

| 檢定項目 | 樣本數 n | Spearman ρ (p / p_adj) | Pearson r (p) | 判讀 |
|---|---:|---|---|---|
| Fear & Greed 指數 vs BTC 當日報酬率 | 179 | +0.005 (p=0.9418 / adj=1.0000) | +0.122 (p=0.1032) | 未達 95% 統計顯著水準（n=179，Spearman ρ=+0.005, p=0.942, p_adj=1.000），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。 |
| Fear & Greed 指數 vs BTC 隔日報酬率（領先性檢定） | 178 | +0.018 (p=0.8170 / adj=1.0000) | +0.110 (p=0.1448) | 未達 95% 統計顯著水準（n=178，Spearman ρ=+0.018, p=0.817, p_adj=1.000），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。 |
| 合約資金費率 vs BTC 日內振幅（波動度） | 166 | -0.024 (p=0.7554 / adj=1.0000) | -0.109 (p=0.1630) | 未達 95% 統計顯著水準（n=166，Spearman ρ=-0.024, p=0.755, p_adj=1.000），代表不宜單靠此指標做單向預測，需搭配技術位階綜合判讀。 |
| 合約資金費率 vs BTC 當日報酬率 | 166 | +0.160 (p=0.0397 / adj=0.1588) | +0.126 (p=0.1050) | 單次 Spearman 檢定達邊際顯著（ρ=+0.160, p=0.0397），但經 Holm-Bonferroni 校正後未達顯著（p_adj=0.1588, m=4），實務解讀宜保守。 |
| 即時媒體輿情分數 vs BTC 當日報酬率 | 4 | 樣本不足 | — | 樣本累積觀察中（n=4 < 14），統計檢定力不足，暫不做推論檢定。 |

## 5. 推播紅綠燈近 179 日歷史回測與告警疲乏比較

- 回測區間：`2026-06-13` ~ `2026-12-08`（歷史回測覆蓋近 179 個已收盤日 K，採用 4 項可長期回溯之市場訊號（RSI 14、Fear & Greed、永續資金費率、14 期波動度）；台外媒情緒分歧因 RSS 僅保留近期文章不納入歷史回測。）

| 風控模式 | 紅燈佔比 | 黃燈佔比 | 綠燈佔比 | 紅燈隔日平均絕對報酬 | 紅燈日隔日劇烈波動(≥4%)率 | Mann-Whitney U (隔日波動 p) |
|---|---:|---:|---:|---:|---:|---|
| 平衡抗疲乏模式（預設） | 15.1% (27天) | 72.6% (130天) | 12.3% (22天) | 2.80% | 23.1% | p=0.0176 |
| 嚴格合規模式 | 39.1% (70天) | 48.6% (87天) | 12.3% (22天) | 2.08% | 13.0% | p=0.0003 |

- 平衡模式判讀：紅燈日隔日平均絕對波動 2.80%（非紅燈日 1.36%），Mann-Whitney U 檢定達顯著（隔日波動 p=0.0176、日內振幅 p=0.0000），證實紅燈確實能提前攔截高波動時段。
- 嚴格模式疲乏診斷：紅燈觸發率達 39.1%，實務行銷團隊容易產生告警疲乏，建議改用平衡模式或放寬門檻。

## 6. 雙語情緒詞典驗證結果（Golden Set）

- 驗證集規模：**50 篇**（英文 + 台灣繁體中文，含否定詞與總經利率案例）
- 整體 Accuracy：**94.0%**｜Macro-F1：**0.9172**

| 類別 | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| `bullish` | 0.909 | 1.000 | 0.952 | 20 |
| `neutral` | 1.000 | 0.700 | 0.824 | 10 |
| `bearish` | 0.952 | 1.000 | 0.976 | 20 |

## 7. 當下內容選題與推播建議

- 風控模式：平衡抗疲乏模式（至少 2 項紅燈才啟動紅燈警戒，單項紅燈升為黃燈提醒）
- 燈號狀態：紅燈警戒｜建議啟動冷卻模式並加註風險警語
- 主要話題：技術與鏈上生態
- 切角方向：從「技術與鏈上生態」切入，整理目前關鍵位階與波動風險，避免單邊看多或看空說法。
- 建議語氣：客觀冷靜、帶數據來源、優先交代風險（不用追高或保證獲利字眼）
- 優先通路：長文專欄 / App 風險提醒 / 深度週報（先減少高頻促銷推播）
- 推播節奏：每天最多 1 次，聚焦重大位階與風險提醒
- 建議警語：【強制警語】加密資產價格波動大，本內容僅為公開行情與媒體資料整理，不構成投資建議或獲利保證，請依自身風險承受度評估。

### 各主題台外媒「群組內部比重差」觀察（已消除 RSS 篇數上限偏差）

- **技術與鏈上生態**（整體 SOV 34.2%｜台媒 25.0% vs 外媒 36.6%，差值 +11.6 pp｜外媒比重較高（資訊差機會））：外媒與社群將 36.6% 版面聚焦於「技術與鏈上生態」，高於台灣媒體的 25.0%（+11.6 pp（約 1.46x）），適合優先整理中文重點懶人包補齊跨區資訊差。
- **其他幣圈動態**（整體 SOV 28.2%｜台媒 16.7% vs 外媒 31.2%，差值 +14.5 pp｜長尾／一般幣圈動態）：「其他幣圈動態」佔整體聲量 28.2%（台媒 16.7% vs 外媒 31.2%），屬非核心主題長尾快訊，建議以每週精選摘要形式彙整即可。
- **ETF與機構資金**（整體 SOV 13.7%｜台媒 16.7% vs 外媒 12.9%，差值 -3.8 pp｜台外媒敘事接近・多空拉鋸）：「ETF與機構資金」在台媒（16.7%）與外媒（12.9%）比重相近、情緒中性拉鋸（+0.11），適合整理多空雙方核心論點做成對照表。
- **總經與利率政策**（整體 SOV 11.1%｜台媒 25.0% vs 外媒 7.5%，差值 -17.5 pp｜台媒關注度領先外媒）：台灣媒體對「總經與利率政策」的版面比重達 25.0%，高於外媒的 7.5%（-17.5 pp），適合補充海外數據與反方觀點，避免在地社群同溫層偏誤。
- **價格走勢與市場情緒**（整體 SOV 6.0%｜台媒 8.3% vs 外媒 5.4%，差值 -2.9 pp｜台外媒敘事接近・多空拉鋸）：「價格走勢與市場情緒」在台媒（8.3%）與外媒（5.4%）比重相近、情緒中性拉鋸（-0.19），適合整理多空雙方核心論點做成對照表。
- **法規與合規監管**（整體 SOV 6.0%｜台媒 8.3% vs 外媒 5.4%，差值 -2.9 pp｜情緒明顯偏空）：「法規與合規監管」佔整體聲量 6.0% 且語氣明顯偏空（-0.20），建議對照技術位階補充另一側風險與數據佐證。
- **衍生品與市場波動**（整體 SOV 0.9%｜台媒 0.0% vs 外媒 1.1%，差值 +1.1 pp｜情緒明顯偏空）：「衍生品與市場波動」佔整體聲量 0.9% 且語氣明顯偏空（-0.67），建議對照技術位階補充另一側風險與數據佐證。

### 近期文章樣本（前 8 篇）

- `[Cointelegraph]` `[技術與鏈上生態]`（+0.00）[Here’s what happened in crypto today](https://cointelegraph.com/news/what-happened-in-crypto-today?utm_source=rss_feed&utm_medium=rss&utm_campaign=rss_partner_inbound)
- `[Cointelegraph]` `[總經與利率政策]`（-0.49）[Fed’s Warsh holds hawkish line as inflation outlook shows signs of relief](https://cointelegraph.com/news/feds-warsh-signals-changes-to-interest-rate-forecasts-in-2027?utm_source=rss_feed&utm_medium=rss&utm_campaign=rss_partner_inbound)
- `[ABMedia]` `[法規與合規監管]`（-0.44）[輝達補交季報：台灣出貨涉一客戶恐遭重罰，SEC、司法部都在查](https://abmedia.io/nvidia-10q-q3-fy2027-filed)
- `[Decrypt]` `[總經與利率政策]`（+0.14）[AI Productivity Gains Won’t Prevent More Rate Hikes, Fed Chair Says](https://decrypt.co/384925/ai-productivity-gains-rate-hikes-fed)
- `[Cointelegraph]` `[價格走勢與市場情緒]`（+0.25）[Cypherpunk moves to shore up share price with reverse stock split](https://cointelegraph.com/news/cypherpunk-shore-up-share-price-reverse-stock-split-nasdaq?utm_source=rss_feed&utm_medium=rss&utm_campaign=rss_partner_inbound)
- `[HackerNews]` `[技術與鏈上生態]`（+0.00）[13 Quantum Computers with 1450 Qubits Could Crack a Bitcoin Key in 21 Seconds](https://decrypt.co/384889/google-13-quantum-computers-crack-bitcoin-21-seconds)
- `[Cointelegraph]` `[法規與合規監管]`（+0.00）[Lummis says US regulators could use stalled CLARITY Act as regulatory blueprint](https://cointelegraph.com/news/lummis-us-sec-cftc-stalled-clarity-act-regulatory-blueprint?utm_source=rss_feed&utm_medium=rss&utm_campaign=rss_partner_inbound)
- `[Decrypt]` `[技術與鏈上生態]`（+0.50）[Ethereum Foundation Enters 'War Mode' Against Quantum Threat, Eyes Early 2027 Upgrade](https://decrypt.co/384923/ethereum-foundation-war-mode-quantum-threat-2027-upgrade)
