"""黃金驗證集（Golden Set）情緒分類準確率、Macro-F1 與混淆矩陣評估模組。"""

from __future__ import annotations

import argparse
import functools
import json
import sys
from pathlib import Path
from typing import Any

from src.sentiment import analyze_post

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GOLDEN_SET_PATH = PROJECT_ROOT / "data" / "sentiment_golden_set.json"
LABELS: tuple[str, ...] = ("bullish", "neutral", "bearish")


def _compute_metrics(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    total = len(pairs)
    correct = sum(1 for exp, pred in pairs if exp == pred)
    accuracy = round(correct / total, 4) if total else 0.0

    confusion: dict[str, dict[str, int]] = {
        exp: {pred: 0 for pred in LABELS} for exp in LABELS
    }
    for exp, pred in pairs:
        if exp in confusion and pred in confusion[exp]:
            confusion[exp][pred] += 1

    per_class: dict[str, dict[str, Any]] = {}
    f1_scores: list[float] = []
    for lbl in LABELS:
        tp = confusion[lbl][lbl]
        fp = sum(confusion[other][lbl] for other in LABELS if other != lbl)
        fn = sum(confusion[lbl][other] for other in LABELS if other != lbl)
        support = sum(confusion[lbl].values())
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        per_class[lbl] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }
        if support > 0:
            f1_scores.append(f1)

    macro_f1 = round(sum(f1_scores) / len(f1_scores), 4) if f1_scores else 0.0
    return {
        "total": total,
        "correct": correct,
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "per_class": per_class,
        "confusion_matrix": confusion,
    }


@functools.lru_cache(maxsize=4)
def _evaluate_golden_set_cached(resolved_path: str, mtime_ns: int) -> dict[str, Any]:
    path = Path(resolved_path)
    items = json.loads(path.read_text(encoding="utf-8"))
    all_pairs: list[tuple[str, str]] = []
    lang_pairs: dict[str, list[tuple[str, str]]] = {"en": [], "zh-TW": []}
    negation_pairs: list[tuple[str, str]] = []
    errors: list[dict[str, Any]] = []

    for item in items:
        expected = str(item["expected_label"])
        res = analyze_post(item.get("title", ""), item.get("summary", ""))
        predicted = res["sentiment_label"]
        all_pairs.append((expected, predicted))

        lang = str(item.get("language", "en"))
        lang_pairs.setdefault(lang, []).append((expected, predicted))
        if item.get("category") == "negation":
            negation_pairs.append((expected, predicted))

        if predicted != expected:
            errors.append({
                "id": item.get("id"),
                "language": lang,
                "category": item.get("category"),
                "title": item.get("title"),
                "expected": expected,
                "predicted": predicted,
                "score": res["sentiment_score"],
                "matched_keywords": res["matched_keywords"],
            })

    overall = _compute_metrics(all_pairs)
    by_language = {
        lang: _compute_metrics(pairs)
        for lang, pairs in lang_pairs.items()
        if pairs
    }
    negation_metrics = _compute_metrics(negation_pairs) if negation_pairs else None

    return {
        "dataset_path": str(path.name),
        "benchmark_note": "此 50 篇雙語驗證集為詞典調優與 CI 回歸基準（in-sample regression benchmark），反映詞典規則覆蓋率與已知邊界。",
        **overall,
        "by_language": by_language,
        "negation_subset": negation_metrics,
        "error_count": len(errors),
        "error_samples": errors[:8],
    }


def evaluate_golden_set(golden_path: str | Path | None = None) -> dict[str, Any] | None:
    """Run analyze_post() over the curated Golden Set (cached by file mtime) and return metrics."""
    path = (Path(golden_path) if golden_path else DEFAULT_GOLDEN_SET_PATH).resolve()
    if not path.exists():
        return None
    return _evaluate_golden_set_cached(str(path), path.stat().st_mtime_ns)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate sentiment lexicon on curated Golden Set.")
    parser.add_argument("--path", default=None, help="Optional path to Golden Set JSON.")
    parser.add_argument("--min-f1", type=float, default=0.0, help="Fail with exit 1 if macro_f1 is below this threshold.")
    args = parser.parse_args()

    report = evaluate_golden_set(args.path)
    if report is None:
        print("Golden set file not found.", file=sys.stderr)
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.min_f1 > 0 and report["macro_f1"] < args.min_f1:
        print(
            f"Macro-F1 {report['macro_f1']:.4f} is below required threshold {args.min_f1:.4f}.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
