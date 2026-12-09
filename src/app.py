"""Flask web application and REST API for BTC Pulse Analytics."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request, send_from_directory

from src.analytics import (
    get_analytics_payload,
    get_guardrails_payload,
    get_klines_from_db,
    get_overview_payload,
    get_sentiment_payload,
)
from src.db import (
    SQL_QUERY_CATALOG,
    ensure_seed_db,
    get_connection,
    init_db,
    load_sql_text,
    run_catalog_query,
    run_readonly_sql,
)
from src.indicators import build_technical_package
from src.scraper import ScrapeBusyError, ScrapeCooldownError, run_full_scrape
from src.sentiment_eval import evaluate_golden_set

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"


def create_app(db_path: str | Path | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__, static_folder=str(WEB_DIR), static_url_path="")
    app.config["JSON_AS_ASCII"] = False
    app.config["DB_PATH"] = db_path

    # On cloud cold start (default DB path), hydrate immediately from bundled seed SQLite if empty.
    if db_path is None:
        ensure_seed_db()
    init_db(db_path)

    def _db() -> str | Path | None:
        return app.config.get("DB_PATH")

    @app.route("/")
    def index() -> Response:
        if (WEB_DIR / "index.html").exists():
            return send_from_directory(WEB_DIR, "index.html")
        return jsonify({
            "service": "BTC Pulse Analytics API",
            "status": "running",
            "note": "Frontend web/index.html is not installed yet.",
        })

    @app.route("/api/health")
    def api_health() -> Response:
        with get_connection(_db()) as conn:
            klines_cnt = conn.execute("SELECT COUNT(*) FROM klines").fetchone()[0]
            posts_cnt = conn.execute("SELECT COUNT(*) FROM media_posts").fetchone()[0]
            fg_cnt = conn.execute("SELECT COUNT(*) FROM fear_greed").fetchone()[0]
            fr_cnt = conn.execute("SELECT COUNT(*) FROM funding_rates").fetchone()[0]
        return jsonify({
            "status": "ok",
            "counts": {
                "klines": klines_cnt,
                "media_posts": posts_cnt,
                "fear_greed": fg_cnt,
                "funding_rates": fr_cnt,
            },
        })

    @app.route("/api/overview")
    def api_overview() -> Response:
        return jsonify(get_overview_payload(db_path=_db()))

    @app.route("/api/market")
    def api_market() -> Response:
        interval = request.args.get("interval", "4h")
        if interval not in ("1h", "4h", "1d"):
            return jsonify({"error": "不支援的 K 線週期，請選擇 1h、4h 或 1d。"}), 400

        fib_mode = request.args.get("fib_mode", "auto")
        if fib_mode not in ("auto", "manual"):
            return jsonify({"error": "fib_mode 僅支援 auto 或 manual。"}), 400

        try:
            fib_lookback = int(request.args.get("fib_lookback", "100"))
            fib_start_raw = request.args.get("fib_start")
            fib_end_raw = request.args.get("fib_end")
            fib_start = float(fib_start_raw) if fib_start_raw not in (None, "") else None
            fib_end = float(fib_end_raw) if fib_end_raw not in (None, "") else None
        except ValueError:
            return jsonify({"error": "斐波那契參數格式錯誤，請輸入有效數字。"}), 400

        candles = get_klines_from_db(interval=interval, limit=365, db_path=_db())
        try:
            package = build_technical_package(
                candles,
                fib_mode=fib_mode,
                fib_lookback=fib_lookback,
                fib_start=fib_start,
                fib_end=fib_end,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        return jsonify({"interval": interval, **package})

    @app.route("/api/sentiment")
    def api_sentiment() -> Response:
        channel = request.args.get("channel", "all")
        topic = request.args.get("topic", "all")
        sentiment = request.args.get("sentiment", "all")
        query = request.args.get("q", "")
        try:
            limit = min(200, max(1, int(request.args.get("limit", "80"))))
        except ValueError:
            limit = 80
        payload = get_sentiment_payload(
            channel=channel,
            topic=topic,
            sentiment=sentiment,
            query=query,
            limit=limit,
            db_path=_db(),
        )
        return jsonify(payload)

    @app.route("/api/sentiment/eval")
    def api_sentiment_eval() -> Response:
        result = evaluate_golden_set()
        if result is None:
            return jsonify({"error": "尚未找到黃金驗證集檔案。"}), 404
        return jsonify(result)

    @app.route("/api/analytics")
    def api_analytics() -> Response:
        return jsonify(get_analytics_payload(db_path=_db()))

    @app.route("/api/guardrails", methods=["GET"])
    def api_guardrails_get() -> Response:
        policy_mode = request.args.get("policy_mode")
        try:
            payload = get_guardrails_payload(policy_mode=policy_mode, db_path=_db())
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(payload)

    @app.route("/api/guardrails/evaluate", methods=["POST"])
    def api_guardrails_evaluate() -> Response:
        body = request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return jsonify({"error": "請求內容必須為 JSON 物件。"}), 400
        policy_mode = body.get("policy_mode")
        thresholds = body.get("thresholds", body)
        if thresholds is not None and not isinstance(thresholds, dict):
            return jsonify({"error": "thresholds 必須為 JSON 物件。"}), 400
        try:
            payload = get_guardrails_payload(
                thresholds=thresholds,
                policy_mode=policy_mode,
                db_path=_db(),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(payload)

    @app.route("/api/sql-queries", methods=["GET"])
    def api_sql_queries_list() -> Response:
        items = []
        for meta in SQL_QUERY_CATALOG:
            _, sql_text = load_sql_text(meta["id"])
            items.append({**meta, "sql": sql_text})
        return jsonify({"queries": items})

    @app.route("/api/sql-queries/run", methods=["POST"])
    def api_sql_queries_run() -> Response:
        body = request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return jsonify({"error": "請求內容必須為 JSON 物件。"}), 400
        query_id = body.get("query_id")
        custom_sql = body.get("sql")
        try:
            if query_id:
                result = run_catalog_query(str(query_id), db_path=_db())
            elif custom_sql:
                result = run_readonly_sql(str(custom_sql), db_path=_db())
            else:
                return jsonify({"error": "請提供 query_id 或唯讀 sql 語句。"}), 400
        except (KeyError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            return jsonify({"error": f"SQL 執行失敗：{exc}"}), 400
        return jsonify(result)

    @app.route("/api/scrape/refresh", methods=["POST"])
    def api_scrape_refresh() -> Response:
        try:
            summary = run_full_scrape(db_path=_db(), enforce_cooldown=True)
        except ScrapeCooldownError as exc:
            return jsonify({
                "error": str(exc),
                "retry_after_seconds": exc.remaining_seconds,
            }), 429
        except ScrapeBusyError as exc:
            return jsonify({"error": str(exc)}), 409
        status_code = 200 if summary["status"] in ("success", "partial") else 502
        return jsonify(summary), status_code

    @app.route("/api/export/posts.csv")
    def api_export_posts_csv() -> Response:
        channel = request.args.get("channel", "all")
        topic = request.args.get("topic", "all")
        sentiment = request.args.get("sentiment", "all")
        query = request.args.get("q", "")
        payload = get_sentiment_payload(
            channel=channel,
            topic=topic,
            sentiment=sentiment,
            query=query,
            limit=500,
            db_path=_db(),
        )
        output = io.StringIO()
        output.write("\ufeff")  # UTF-8 BOM for clean Excel zh-TW rendering
        fieldnames = [
            "published_at", "channel_group", "source", "language",
            "primary_topic", "sentiment_label", "sentiment_score",
            "engagement_score", "matched_keywords", "title", "url",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in payload["posts"]:
            writer.writerow(row)
        return Response(
            output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=btc_media_sentiment_posts.csv"},
        )

    @app.route("/api/export/regime_summary.csv")
    def api_export_regime_csv() -> Response:
        result = run_catalog_query("03_regime_performance_matrix", db_path=_db())
        output = io.StringIO()
        output.write("\ufeff")
        fieldnames = result["columns"] or [
            "sentiment_regime", "sample_days", "low_sample_flag", "avg_fg_index",
            "avg_daily_return_pct", "avg_next_day_return_pct",
            "avg_intraday_range_pct", "next_day_win_rate_pct",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow(row)
        return Response(
            output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=btc_regime_performance_matrix.csv"},
        )

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="127.0.0.1", port=5050, debug=False)
