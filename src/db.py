"""SQLite 連線、建表與唯讀 SQL 執行封裝。"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "btc_pulse.db"
SQL_DIR = PROJECT_ROOT / "sql"

SQL_QUERY_CATALOG: list[dict[str, str]] = [
    {
        "id": "01_channel_sentiment_comparison",
        "filename": "01_channel_sentiment_comparison.sql",
        "title": "各媒體與社群通路聲量與情緒對比",
        "description": "比較台灣繁中媒體、國際加密媒體與科技社群的貼文量、聲量佔比（SOV）、平均情緒與多空結構。",
    },
    {
        "id": "02_topic_share_of_voice",
        "filename": "02_topic_share_of_voice.sql",
        "title": "熱門議題聲量佔比（Topic SOV）與跨區覆蓋",
        "description": "統計六大主題的聲量佔比、情緒強度，以及台媒／外媒／社群各自的報導分佈。",
    },
    {
        "id": "03_regime_performance_matrix",
        "filename": "03_regime_performance_matrix.sql",
        "title": "恐慌貪婪情緒區間 × BTC 歷史報酬與波動矩陣",
        "description": "使用 CTE 與 LAG/LEAD 視窗函數，檢視各情緒區間下 BTC 當日報酬、隔日勝率與日內振幅。",
    },
    {
        "id": "04_daily_sentiment_vs_price",
        "filename": "04_daily_sentiment_vs_price.sql",
        "title": "每日價格、資金費率、恐慌指數與輿情對齊寬表",
        "description": "整合日 K、合約資金費率、Fear & Greed 與媒體情緒（近 90 日），供相關性與領先滯後檢定使用。",
    },
]

_FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)


def get_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve the active SQLite database path."""
    if db_path is not None:
        return Path(db_path)
    env_path = os.environ.get("BTC_PULSE_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row_factory set to sqlite3.Row."""
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str | Path | None = None) -> Path:
    """Create all tables and indexes from sql/schema.sql."""
    path = get_db_path(db_path)
    schema_sql = (SQL_DIR / "schema.sql").read_text(encoding="utf-8")
    with get_connection(path) as conn:
        conn.executescript(schema_sql)
        conn.commit()
    return path


def load_sql_text(query_id: str) -> tuple[dict[str, str], str]:
    """Load catalog metadata and SQL source text for a registered query_id."""
    for item in SQL_QUERY_CATALOG:
        if item["id"] == query_id:
            sql_path = SQL_DIR / item["filename"]
            return item, sql_path.read_text(encoding="utf-8")
    raise KeyError(f"Unknown SQL query id: {query_id}")


def validate_readonly_sql(sql_text: str) -> str:
    """Ensure SQL text is strictly a single read-only SELECT / WITH statement."""
    cleaned = sql_text.strip()
    if not cleaned:
        raise ValueError("SQL 語句不可為空。")
    # 濾掉註解行再檢查開頭關鍵字
    lines = [
        line for line in cleaned.splitlines()
        if not line.strip().startswith("--")
    ]
    effective = "\n".join(lines).strip()
    if not effective:
        raise ValueError("SQL 語句僅包含註解。")
    # 只允許單一查詢，尾端分號可接受
    body_without_trailing_semi = effective[:-1] if effective.endswith(";") else effective
    if ";" in body_without_trailing_semi:
        raise ValueError("僅允許執行單一唯讀查詢語句。")
    if not re.match(r"^(SELECT|WITH)\b", effective, re.IGNORECASE):
        raise ValueError("僅允許執行 SELECT 或 WITH 開頭的唯讀查詢。")
    if _FORBIDDEN_SQL_PATTERN.search(effective):
        raise ValueError("偵測到非唯讀 SQL 關鍵字，已拒絕執行。")
    return cleaned


def run_readonly_sql(
    sql_text: str,
    db_path: str | Path | None = None,
    max_rows: int = 200,
) -> dict[str, Any]:
    """Execute a validated read-only SQL query and return columns, rows, and timing."""
    validated = validate_readonly_sql(sql_text)
    t0 = time.perf_counter()
    with get_connection(db_path) as conn:
        cursor = conn.execute(validated)
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        fetched = cursor.fetchmany(max_rows + 1)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    truncated = len(fetched) > max_rows
    rows = [dict(row) for row in fetched[:max_rows]]
    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "execution_ms": elapsed_ms,
        "sql": validated,
    }


def run_catalog_query(
    query_id: str,
    db_path: str | Path | None = None,
    max_rows: int = 200,
) -> dict[str, Any]:
    """Run one of the curated analytical .sql files and return metadata + results."""
    meta, sql_text = load_sql_text(query_id)
    result = run_readonly_sql(sql_text, db_path=db_path, max_rows=max_rows)
    return {**meta, **result}
