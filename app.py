"""Convenience root entrypoint: run `python app.py` to launch BTC Pulse Analytics."""

from __future__ import annotations

import os

from src.app import create_app
from src.db import ensure_seed_db, get_connection, init_db
from src.scraper import run_full_scrape


def main() -> None:
    ensure_seed_db()
    init_db()
    # Auto-bootstrap with live public data if database is still empty
    with get_connection() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM klines").fetchone()[0]
    if cnt == 0:
        print("資料庫尚未初始化，正在抓取最新公開行情與輿情資料...")
        summary = run_full_scrape()
        print(f"抓取完成：{summary['status']}（{summary['sources_ok']}/{summary['sources_total']} 來源成功）")

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5050"))
    print(f"BTC Pulse Analytics 啟動中：http://{host}:{port}")
    app = create_app()
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
