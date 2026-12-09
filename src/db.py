"""SQLite 連線、原子種子初始化、建表與三層原生唯讀 SQL 安全執行封裝。"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import sqlite3
import time
import urllib.parse
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "btc_pulse.db"
SEED_DB_PATH = PROJECT_ROOT / "data" / "seed_btc_pulse.db"
SQL_DIR = PROJECT_ROOT / "sql"

MAX_SQL_TEXT_LENGTH = 10_000
READONLY_SQLITE_MAX_BLOB_BYTES = 1_000_000  # 1 MB hard cap prevents randomblob/printf OOM DoS
READONLY_SQLITE_MAX_SQL_BYTES = 20_000

SQL_QUERY_CATALOG: list[dict[str, str]] = [
    {
        "id": "01_channel_sentiment_comparison",
        "filename": "01_channel_sentiment_comparison.sql",
        "title": "各媒體與社群通路聲量與情緒對比（近 7 日）",
        "description": "以近 7 日滾動視窗比較台灣繁中媒體、國際加密媒體與科技社群的貼文量、聲量佔比（SOV）、平均情緒與多空結構。",
    },
    {
        "id": "02_topic_share_of_voice",
        "filename": "02_topic_share_of_voice.sql",
        "title": "熱門議題聲量佔比與台外媒群組內部比重差（近 7 日）",
        "description": "使用視窗函數計算各主題在台媒與外媒／社群各自內部的佔比（Within-group SOV%）、百分點落差與相對倍數，排除來源篇數上限偏差。",
    },
    {
        "id": "03_regime_performance_matrix",
        "filename": "03_regime_performance_matrix.sql",
        "title": "恐慌貪婪情緒區間 × BTC 歷史報酬與波動矩陣",
        "description": "排除尚未收盤的 UTC 當日日 K，使用 CTE 與 LAG/LEAD 視窗函數檢視各情緒區間下 BTC 當日報酬、隔日勝率與低樣本標記。",
    },
    {
        "id": "04_daily_sentiment_vs_price",
        "filename": "04_daily_sentiment_vs_price.sql",
        "title": "每日價格、資金費率、恐慌指數與輿情對齊寬表（近 180 日）",
        "description": "排除未收盤日 K 並對齊近 180 天日線價格、合約資金費率、Fear & Greed 與媒體情緒，供 Spearman 相關性與紅綠燈回測使用。",
    },
]

_FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)

# SQLite authorizer action codes permitted for read-only analytical queries.
_ALLOWED_AUTHORIZER_ACTIONS: frozenset[int] = frozenset({
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
})
_BLOCKED_SQL_FUNCTIONS: frozenset[str] = frozenset({
    "load_extension",
})


def _readonly_authorizer(
    action: int,
    arg1: str | None,
    arg2: str | None,
    dbname: str | None,
    source: str | None,
) -> int:
    if action not in _ALLOWED_AUTHORIZER_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in _BLOCKED_SQL_FUNCTIONS:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _strip_sql_comments_and_literals(sql_text: str) -> str:
    """Replace SQL comments, string literals, and quoted identifiers with spaces for safe syntax checks."""
    out: list[str] = []
    i = 0
    n = len(sql_text)
    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""
        # Single-line comment --
        if ch == "-" and nxt == "-":
            i += 2
            while i < n and sql_text[i] != "\n":
                i += 1
            out.append(" ")
            continue
        # Block comment /* ... */
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (sql_text[i] == "*" and sql_text[i + 1] == "/"):
                i += 1
            i = min(n, i + 2)
            out.append(" ")
            continue
        # Single-quoted string literal '...' or double-quoted / backtick identifier
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            while i < n:
                if sql_text[i] == quote:
                    if i + 1 < n and sql_text[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            out.append(" '' ")
            continue
        # Bracket-quoted identifier [...]
        if ch == "[":
            i += 1
            while i < n and sql_text[i] != "]":
                i += 1
            i = min(n, i + 1)
            out.append(" '' ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def get_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve the active SQLite database path."""
    if db_path is not None:
        return Path(db_path)
    env_path = os.environ.get("BTC_PULSE_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def ensure_seed_db(db_path: str | Path | None = None) -> bool:
    """Atomically hydrate target DB from bundled seed_btc_pulse.db when starting on an empty disk."""
    target = get_db_path(db_path)
    if not SEED_DB_PATH.exists():
        return False
    if target.resolve() == SEED_DB_PATH.resolve():
        return False

    needs_seed = not target.exists() or target.stat().st_size == 0
    if not needs_seed:
        try:
            with contextlib.closing(sqlite3.connect(str(target), timeout=5.0)) as conn:
                row = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='klines'"
                ).fetchone()
                if not row:
                    needs_seed = True
                else:
                    cnt = conn.execute("SELECT COUNT(*) FROM klines").fetchone()[0]
                    needs_seed = cnt == 0
        except sqlite3.Error:
            needs_seed = True

    if needs_seed:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        try:
            shutil.copy2(SEED_DB_PATH, tmp_path)
            os.replace(tmp_path, target)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        return True
    return False


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a writable SQLite connection with WAL mode and busy_timeout enabled."""
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    return conn


def get_readonly_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a true SQLite read-only connection (mode=ro + query_only + C-level authorizer + memory limits)."""
    path = get_db_path(db_path).resolve()
    encoded = urllib.parse.quote(path.as_posix(), safe="/:")
    uri = f"file:{encoded}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    if hasattr(conn, "setlimit"):
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, READONLY_SQLITE_MAX_BLOB_BYTES)
        conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, READONLY_SQLITE_MAX_SQL_BYTES)
    conn.set_authorizer(_readonly_authorizer)
    return conn


def init_db(db_path: str | Path | None = None) -> Path:
    """Create all tables and indexes from sql/schema.sql."""
    path = get_db_path(db_path)
    schema_sql = (SQL_DIR / "schema.sql").read_text(encoding="utf-8")
    with contextlib.closing(get_connection(path)) as conn:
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
    """Ensure SQL text is strictly a single read-only SELECT / WITH statement within length limits."""
    cleaned = sql_text.strip()
    if not cleaned:
        raise ValueError("SQL 語句不可為空。")
    if len(cleaned) > MAX_SQL_TEXT_LENGTH:
        raise ValueError(f"SQL 語句過長（上限 {MAX_SQL_TEXT_LENGTH} 字元）。")

    stripped = _strip_sql_comments_and_literals(cleaned).strip()
    if not stripped:
        raise ValueError("SQL 語句僅包含註解。")

    body_without_trailing_semi = stripped[:-1].strip() if stripped.endswith(";") else stripped
    if ";" in body_without_trailing_semi:
        raise ValueError("僅允許執行單一唯讀查詢語句。")
    if not re.match(r"^(SELECT|WITH)\b", body_without_trailing_semi, re.IGNORECASE):
        raise ValueError("僅允許執行 SELECT 或 WITH 開頭的唯讀查詢。")
    if _FORBIDDEN_SQL_PATTERN.search(body_without_trailing_semi):
        raise ValueError("偵測到非唯讀 SQL 關鍵字，已拒絕執行。")
    return cleaned


def run_readonly_sql(
    sql_text: str,
    db_path: str | Path | None = None,
    max_rows: int = 200,
    timeout_seconds: float = 2.0,
) -> dict[str, Any]:
    """Execute a validated read-only SQL query via native SQLite mode=ro + authorizer + memory/time guards."""
    validated = validate_readonly_sql(sql_text)
    t0 = time.perf_counter()
    deadline = time.monotonic() + max(0.1, float(timeout_seconds))

    try:
        with contextlib.closing(get_readonly_connection(db_path)) as conn:
            conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 5000)
            cursor = conn.execute(validated)
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            fetched = cursor.fetchmany(max_rows + 1)
    except sqlite3.OperationalError as exc:
        msg = str(exc).lower()
        if "interrupted" in msg:
            raise ValueError(f"SQL 查詢執行逾時（超過 {timeout_seconds:g} 秒），已強制中止。") from exc
        if "string or blob too big" in msg or "too large" in msg:
            raise ValueError("SQL 查詢配置之字串或 Blob 超出安全記憶體上限（1 MB），已拒絕執行。") from exc
        if "not authorized" in msg or "readonly" in msg:
            raise ValueError("SQLite 原生唯讀保護已拒絕此操作。") from exc
        raise
    except sqlite3.DataError as exc:
        raise ValueError("SQL 查詢配置之資料超出安全記憶體上限（1 MB），已拒絕執行。") from exc
    except sqlite3.DatabaseError as exc:
        msg = str(exc).lower()
        if "not authorized" in msg:
            raise ValueError("SQLite 原生唯讀保護已拒絕此操作。") from exc
        if "string or blob too big" in msg:
            raise ValueError("SQL 查詢配置之字串或 Blob 超出安全記憶體上限（1 MB），已拒絕執行。") from exc
        raise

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
