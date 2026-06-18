"""Eval harness: runs golden Q&A pairs through the retrieval pipeline and
reports recall@5, citation accuracy, and answer faithfulness.

Can be run standalone:
    python -m tests.eval.run_eval --report

Or via pytest:
    pytest tests/eval/ -v
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

# Ensure backend is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.config import load_settings
from app.mcp.tool_registry import dispatch
from app.rag.retriever import Retriever


GOLDEN_PATH = Path(__file__).parent / "golden_set.json"
REPORT_PATH = Path(__file__).parent / "eval_report.json"


@dataclass
class QuestionResult:
    question: str
    expected_files: list[str]
    expected_doc_type: str
    expected_keywords: list[str]
    retrieved_files: list[str] = field(default_factory=list)
    recall_at_5: float = 0.0
    keyword_hits: list[str] = field(default_factory=list)
    faithfulness: float = 0.0
    error: Optional[str] = None


@dataclass
class EvalReport:
    total_questions: int = 0
    mean_recall_at_5: float = 0.0
    mean_faithfulness: float = 0.0
    questions: list[QuestionResult] = field(default_factory=list)


def _load_golden() -> list[dict]:
    with GOLDEN_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def _check_keywords(text: str, keywords: list[str]) -> list[str]:
    text_lower = text.lower()
    return [kw for kw in keywords if kw.lower() in text_lower]


def evaluate_one(item: dict, settings=None) -> QuestionResult:
    q = item["question"]
    expected_files = item.get("expected_files", [])
    expected_dt = item.get("expected_doc_type", "specs")
    expected_kw = item.get("expected_answer_keywords", [])

    result = QuestionResult(
        question=q,
        expected_files=expected_files,
        expected_doc_type=expected_dt,
        expected_keywords=expected_kw,
    )

    try:
        settings = settings or load_settings()
        retriever = Retriever(settings)
        chunks = retriever.retrieve(expected_dt, q, n_results=5, use_reranker=False)
        result.retrieved_files = list({c.file_name for c in chunks})

        # Recall@5: fraction of expected files in top-5 retrieved
        if expected_files:
            hits = sum(1 for f in expected_files if f in result.retrieved_files)
            result.recall_at_5 = hits / len(expected_files)
        else:
            result.recall_at_5 = 1.0 if result.retrieved_files else 0.0

        # Keyword faithfulness: fraction of expected keywords found in retrieved text
        all_text = " ".join(c.text + " " + (c.parent_text or "") for c in chunks)
        result.keyword_hits = _check_keywords(all_text, expected_kw)
        if expected_kw:
            result.faithfulness = len(result.keyword_hits) / len(expected_kw)
        else:
            result.faithfulness = 1.0 if chunks else 0.0

    except Exception as e:
        result.error = str(e)

    return result


def run_eval() -> EvalReport:
    golden = _load_golden()
    results: list[QuestionResult] = []
    for item in golden:
        results.append(evaluate_one(item))

    report = EvalReport(
        total_questions=len(results),
        questions=results,
    )
    if results:
        report.mean_recall_at_5 = sum(r.recall_at_5 for r in results) / len(results)
        report.mean_faithfulness = sum(r.faithfulness for r in results) / len(results)

    # Persist
    with REPORT_PATH.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "total_questions": report.total_questions,
                "mean_recall_at_5": report.mean_recall_at_5,
                "mean_faithfulness": report.mean_faithfulness,
                "questions": [asdict(q) for q in report.questions],
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    return report


def print_report(report: EvalReport) -> None:
    print(f"\n{'='*60}")
    print(f"SwitchScope Eval Report - {report.total_questions} questions")
    print(f"{'='*60}")
    print(f"Mean Recall@5:     {report.mean_recall_at_5:.1%}")
    print(f"Mean Faithfulness: {report.mean_faithfulness:.1%}")
    print(f"{'='*60}")
    for q in report.questions:
        status = "PASS" if q.recall_at_5 > 0 and q.error is None else "FAIL"
        print(f"\n[{status}] {q.question}")
        if q.error:
            print(f"   ERROR: {q.error}")
            continue
        print(f"   retrieved: {q.retrieved_files}")
        print(f"   recall@5:  {q.recall_at_5:.0%}  faithfulness: {q.faithfulness:.0%}")
        print(f"   keywords:  {q.keyword_hits}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true", help="print detailed report")
    args = parser.parse_args()

    report = run_eval()
    if args.report:
        print_report(report)
    else:
        print(f"Eval complete: recall@5={report.mean_recall_at_5:.1%} "
              f"faithfulness={report.mean_faithfulness:.1%} "
              f"({report.total_questions} questions)")
        print(f"Report saved to {REPORT_PATH}")


if __name__ == "__main__":
    main()
