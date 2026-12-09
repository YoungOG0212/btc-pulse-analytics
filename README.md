# BTC Pulse Analytics

> **English TL;DR (Data & Content Marketing Analytics Portfolio)**
> End-to-end Bitcoin market intelligence, bilingual (EN / zh-TW) public media sentiment ETL, SQLite window-function analytics, and a push-timing compliance guardrail simulator — built with **zero API keys** and **zero frontend build tools**.
> - **Key Empirical Findings (179 Closed Daily Candles)**:
>   - **Alert-Fatigue Reduction**: Switching content-push guardrails from *Strict* (any 1 red signal → 39.1% red days) to *Balanced* (≥ 2 red signals → **15.1% red days**) cuts alert volume by **61%** while capturing **2x higher next-day volatility** (`2.80%` vs `1.36%` mean `|return|`, `23.1%` tail-move ≥ 4% rate; exploratory one-sided Mann-Whitney U `p = 0.0176` on `|return|`, `p < 0.001` on intraday range — caveated for time-series volatility clustering & in-sample threshold tuning).
>   - **Sampling-Bias Correction**: Taiwan RSS feeds cap at 10 posts/feed vs 30+ for global crypto outlets. Replacing raw-count gaps with SQL **Within-Group Share of Voice (`share_gap_pp`)** surfaces real editorial divergence (e.g., Taiwan media allocates `25.0%` to Fed/macro vs `7.5%` globally, `-17.5 pp`).
>   - **Multiple-Testing Discipline**: Non-parametric **Spearman ρ + Holm-Bonferroni** adjustment flags a naive `p = 0.0397` funding-rate correlation (`p_adj = 0.1588`) as non-significant, and enforces an `n >= 14` statistical power floor.
>   - **Regression-Benchmarked Bilingual Lexicon**: Evaluated against a curated 50-headline regression Golden Set (EN + zh-TW + clause-bounded negation rules + longest-match CJK masking): **94.0% Accuracy**, **0.917 Macro-F1** (in-sample tuning benchmark, gated automatically in GitHub Actions CI).

---

平常看 BTC 盤面或規劃金融／加密內容排程時，K 線指標、衍生品資金費率、恐慌指數與台／外媒新聞分散在各處，很難量化「技術位階」與「跨區輿情」之間的落差，也難以在劇烈波動期判斷是否應該降頻推播或強制加註警語。

這個專案將 12 個免金鑰公開資料源統一收斂進 SQLite，透過 **SQL CTE／視窗函數**、**Python 非參數統計檢定**、**50 篇雙語 Golden Set 模型驗證**與 **180 天紅綠燈歷史回測模擬器**，建立一套可解釋、可驗證、可直接部署成雲端 Live Demo 的端到端分析平台。

## 介面預覽（實測畫面）

### 1. 技術面與市場總覽（紅漲綠跌 Canvas K 線 + 200 EMA / 斐波那契 0~1）
![技術面與市場總覽](docs/assets/01_market_overview.png)

### 2. 跨通路輿情雷達（近 7 日滾動視窗 + 群組內部主題佔比差）
![跨通路輿情雷達](docs/assets/02_sentiment_radar.png)

### 3. 統計檢定與內容策略（低樣本警示 + Spearman / Holm-Bonferroni + 50 篇 Golden Set 混淆矩陣）
![統計檢定與情緒區間矩陣](docs/assets/03_quant_analytics.png)
![雙語情緒模型 Golden Set 驗證](docs/assets/04_golden_set_validation.png)

### 4. 推播紅綠燈閘門與近 180 天歷史回測模擬器
![推播時機與合規紅綠燈閘門](docs/assets/05_guardrails_simulator.png)

---

## 核心分析亮點與設計決策

| 分析模組 | 解決的實務／方法論問題 | 核心實作 |
|---|---|---|
| **ETL 清洗與雲端防 451 備援** (`src/scraper.py`) | 解決 RSS 混入純 AI／科技雜訊，以及免費美區雲端呼叫 Binance 遇 HTTP 451 的問題 | 全部 RSS／HN 統一執行 `is_crypto_relevant()`（留存 `filtered_out` 紀錄）；現貨改走 `data-api.binance.vision`，資金費率抓 1000 筆並支援 OKX 公開端點自動 fallback；`ThreadPoolExecutor` 平行抓取 + `threading.Lock` 與冷卻防濫用（HTTP 429） |
| **消除台外媒抽樣偏差** (`sql/01~02.sql`, `src/analytics.py`) | 台媒 RSS 每家上限 10 篇 vs 外媒 30 篇，比絕對篇數會誤判「外媒永遠較熱」 | SQL 視窗函數改算 **群組內部主題佔比（Within-group SOV%）與百分點落差（`share_gap_pp`）**，搭配**近 7 日滾動視窗**防止歷史舊聞稀釋當下訊號 |
| **可驗證的雙語情緒詞典** (`src/sentiment.py`, `src/sentiment_eval.py`) | 傳統詞典易漏總經片語、跨逗號誤反轉或缺乏準確率量化 | 補齊中英文利率／流向片語與**子句邊界內詞界否定反轉**，獨立拆出 `其他幣圈動態`；搭配 50 篇 `data/sentiment_golden_set.json` 實測 **Accuracy 94.0% / Macro-F1 0.917** 並誠實揭露誤差樣本 |
| **統計檢定嚴謹度** (`sql/03~04.sql`, `src/analytics.py`) | 避免未收盤日 K 誤差、小樣本硬算 p-value 與多重檢定偽陽性 | 排除未收盤 UTC 日 K、對齊近 180 天、設定 `n >= 14` 推論門檻（Regime `n < 10` 加低樣本警示）、以非參數 **Spearman ρ** 為主檢定並附 **Holm-Bonferroni 校正** |
| **雙模式紅綠燈與 180 天回測** (`src/guardrails.py`) | 檢驗「任 1 紅即紅」是否引發告警疲乏，驗證紅燈是否真的攔截高波動 | 提供 **平衡抗疲乏模式（≥2 紅才紅）** vs **嚴格合規模式（任 1 紅即紅）** 即時切換，並用單尾 **Mann-Whitney U** 檢定紅燈日隔日波動顯著高於非紅燈日 |
| **三層原生唯讀 SQL 沙箱** (`src/db.py`) | 傳統正則擋關鍵字會誤殺 `LIKE '%update%'` 且缺乏底層寫入防護 | 解析前先剝離註解與字串常值，連線層以 SQLite 原生 `mode=ro` + `PRAGMA query_only=ON` + C 層 `set_authorizer()` 鎖死唯讀，加上 2 秒 `set_progress_handler()` 阻斷遞迴 CTE 攻擊 |

---

## 資料流架構

```mermaid
flowchart LR
    A["公開免金鑰資料源<br/>Binance Vision / OKX Fallback<br/>F&G / 6 RSS / Hacker News"] --> B["平行爬蟲與相關性清洗<br/>scraper.py + sentiment.py"]
    B --> C[("SQLite (WAL)<br/>data/btc_pulse.db<br/>冷啟動內建 seed DB")]
    C --> D["原生唯讀 SQL 沙箱<br/>sql/01~04.sql (近7日/180日)"]
    C --> E["指標與雙模式紅綠燈回測<br/>indicators.py + guardrails.py"]
    D --> F["Spearman + Holm 校正 & 報告<br/>analytics.py + sentiment_eval.py"]
    E --> G["Flask + Gunicorn API<br/>src/app.py"]
    F --> G
    G --> H["零打包互動儀表板<br/>web/ (Canvas K線 + 5分頁)"]
```

---

## 本機執行方式

需求：Python 3.11+

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

啟動後瀏覽 `http://127.0.0.1:5050`。首次啟動若本機 `data/btc_pulse.db` 尚未建立，會優先由 `data/seed_btc_pulse.db` 1 秒載入初始快照，隨時可按右上角「即時爬取最新資料」更新。

### 常用指令

```powershell
# 手動平行重抓全部 12 個公開來源
python -m src.scraper

# 執行 50 篇雙語情緒 Golden Set 驗證（CI 門檻 Macro-F1 >= 0.78）
python -m src.sentiment_eval --min-f1 0.78

# 依目前 SQLite 最新資料重產分析報告（docs/INSIGHTS_REPORT.md）
python -m src.report_generator

# 跑完整 16 項離線單元與 API 整合測試（不需連網）
pytest -v
```

---

## 免費雲端一鍵部署（Render / Hugging Face Spaces）

專案已內建通用 `Dockerfile`、`render.yaml`、`gunicorn` 設定與冷啟動種子資料庫 `data/seed_btc_pulse.db`，容器重啟後 1 秒即可呈現完整看板，並預設開啟 `SCRAPE_COOLDOWN_SECONDS=300` 防止公開 Demo 遭連點濫用。

- **Render（推薦，新加坡節點）**：於 Render 建立 Blueprint 或 Web Service 連結此 Repo，自動讀取 `render.yaml`（`region: singapore`、`healthCheckPath: /api/health`）。
- **Hugging Face Spaces（Docker）**：建立新的 Docker Space 並推送本 Repo（容器預設監聽 `PORT=7860` 且 `/app/data` 已設非 root 可寫權限）。

---

## 目錄結構

```text
.
├── app.py                        # 本機啟動入口
├── Dockerfile                    # Render / HF Spaces 通用容器設定
├── render.yaml                   # Render 新加坡免費方案部署定義
├── .github/workflows/ci.yml      # GitHub Actions CI（pytest + Golden Set F1 門檻）
├── data/
│   ├── seed_btc_pulse.db         # 雲端冷啟動用驗證種子資料庫
│   └── sentiment_golden_set.json # 50 篇雙語人工標註情緒驗證集
├── sql/                          # SQLite schema 與 4 支分析 SQL（CTE + 視窗函數）
├── src/
│   ├── scraper.py                # 平行爬蟲、相關性過濾、OKX 備援與冷卻鎖
│   ├── sentiment.py              # 中英文詞典、子句否定詞反轉與主題分類
│   ├── sentiment_eval.py         # Golden Set 準確率／Macro-F1／混淆矩陣評估
│   ├── indicators.py             # 200 EMA、MACD、RSI(14)、斐波那契 0~1
│   ├── guardrails.py             # 雙風控模式紅綠燈與近 180 天回測（Mann-Whitney U）
│   ├── analytics.py              # Spearman + Holm-Bonferroni 與 Within-group 選題機會
│   ├── report_generator.py       # 自動產出 docs/INSIGHTS_REPORT.md
│   ├── db.py                     # SQLite WAL、種子初始化與三層唯讀沙箱
│   └── app.py                    # Flask REST API 與 UTF-8 BOM CSV 匯出
├── web/                          # HTML / CSS / Vanilla JS（Canvas 圖表，免打包）
├── tests/
│   ├── test_core.py              # 核心指標、SQL、爬蟲與 API 基礎測試
│   └── test_v2_analytics.py      # v2 否定詞、Golden Set、唯讀安全、回測與統計測試
└── docs/
    ├── PRD_SPEC.md               # v2 需求規格、口徑定義與 RACI
    ├── INSIGHTS_REPORT.md        # 依最新實測資料產出的完整分析筆記
    └── assets/                   # 儀表板實測截圖
```

## 免責聲明

所有資料僅來自免金鑰公開端點，供數據分析、量化檢定與作品集研究展示使用，不構成任何投資建議。
