# BTC Pulse Analytics

平常看 BTC 盤面時，K 線指標、衍生品資金費率、恐慌指數跟台／外媒新聞常常要開好幾個分頁對照，很難直接看出「技術位階」和「市場討論熱度」之間到底有沒有落差。這個專案把這些公開資料統一抓進本機 SQLite，搭配 SQL 查詢、Python 統計檢定跟互動儀表板，拿來做技術面判讀，也評估當下適合發什麼切角的內容、需不需要加註風險提醒。

所有資料都來自免金鑰的公開端點，沒有假資料，也不需要額外跑前端打包工具。

## 功能一覽

- **公開資料抓取（`src/scraper.py`）**
  - 行情：Binance 現貨 K 線（`1h`、`4h`、`1d`）、永續合約資金費率
  - 情緒指數：Alternative.me Fear & Greed（近 180 天）
  - 媒體與社群：動區動趨（BlockTempo）、鏈新聞（ABMedia）、區塊客（Blockcast）、Cointelegraph、Decrypt、NewsBTC 的 RSS，加上 Hacker News 的 Bitcoin 相關討論
  - 網頁右上角可以直接觸發更新，單一來源連線失敗不會影響其他來源寫入
- **BTC 技術分析主圖（`src/indicators.py`、`web/js/kline.js`）**
  - 採用台灣習慣的紅漲綠跌蠟燭圖，可切換 `1h / 4h / 1d`
  - 內建 `200 EMA`、`MACD (12, 26, 9)`、`RSI (14)`、成交量與斐波那契 `0 ~ 1`（支援自動回看與手動輸入起終點）
- **媒體輿情與主題分布（`src/sentiment.py`）**
  - 以中英文金融關鍵字詞典計算每篇文章的情緒分數（`-1 ~ +1`）並歸類到六大主題，方便比較台灣媒體與國際媒體的關注焦點差異
  - 支援依通路、主題、情緒與關鍵字篩選，並可匯出 UTF-8 BOM CSV（Excel 直接開不亂碼）
- **SQL 分析與統計檢定（`sql/`、`src/analytics.py`）**
  - 預置 4 支 `.sql` 查詢（CTE、視窗函數 `LAG`/`LEAD`、跨表日期對齊），網頁內建唯讀 SQL 查詢器可直接檢視語法並重跑
  - 用 `scipy.stats` 跑 Pearson r 與 Spearman ρ，檢驗恐慌指數、資金費率與 BTC 報酬／波動之間是否真的達統計顯著
- **內容推播時機紅綠燈（`src/guardrails.py`）**
  - 依據 RSI、恐慌貪婪指數、資金費率、台外媒情緒落差與 14 期波動度，給出綠／黃／紅燈與對應的內容切角、推播頻率建議和風險警語，門檻可在畫面上直接調整試算

## 資料流

```mermaid
flowchart LR
    A["公開資料源<br/>Binance / F&G / RSS / HN"] --> B["爬蟲與情緒標記<br/>scraper.py + sentiment.py"]
    B --> C[("SQLite<br/>data/btc_pulse.db")]
    C --> D["分析 SQL<br/>sql/01~04.sql"]
    C --> E["指標與紅綠燈規則<br/>indicators.py + guardrails.py"]
    D --> F["統計檢定與報告<br/>analytics.py + report_generator.py"]
    E --> G["Flask API<br/>src/app.py"]
    F --> G
    G --> H["前端儀表板<br/>web/"]
```

## 本機執行方式

需求：Python 3.11+

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

啟動後打開瀏覽器連到 `http://127.0.0.1:5050`。第一次啟動若 `data/btc_pulse.db` 是空的，會先自動抓一次公開資料。

### 其他常用指令

```powershell
# 手動重抓一次全部公開資料
python -m src.scraper

# 依目前 SQLite 內的最新資料重產 Markdown 報告（docs/INSIGHTS_REPORT.md）
python -m src.report_generator

# 跑離線單元測試與 API 測試（不用連網）
pytest -v
```

## 目錄結構

```text
.
├── app.py                  # 啟動入口
├── sql/                    # SQLite schema 與 4 支分析查詢
├── src/
│   ├── scraper.py          # 公開 API / RSS 爬蟲
│   ├── sentiment.py        # 中英文詞典情緒與主題標記
│   ├── indicators.py       # EMA200、MACD、RSI、斐波那契計算
│   ├── guardrails.py       # 紅黃綠燈規則與推播建議
│   ├── analytics.py        # SQL 彙整與相關性檢定
│   ├── report_generator.py # 產生 docs/INSIGHTS_REPORT.md
│   ├── db.py               # SQLite 連線與唯讀 SQL 檢查
│   └── app.py              # Flask API 與 CSV 匯出
├── web/                    # HTML / CSS / Vanilla JS（Canvas 圖表，免打包）
├── tests/test_core.py      # 離線測試
└── docs/
    ├── PRD_SPEC.md         # 規格、資料字典與規則定義
    └── INSIGHTS_REPORT.md  # 依實測資料產出的分析筆記
```

## 已知限制

- 情緒分數目前走規則詞典法，優點是好解釋、不用花外部 API 費用，但遇到反諷或雙重否定標題時還是會有誤差。
- RSS 只保留各媒體近期文章，如果想看更長週期的媒體情緒與幣價關聯，需要定時排程持續累積 `media_posts`。
- 資料僅供研究與分析練習，不構成投資建議。
