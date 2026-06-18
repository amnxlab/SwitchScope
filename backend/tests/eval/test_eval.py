"""Pytest wrapper for the eval harness.

Run with: pytest tests/eval/ -v
"""
from __future__ import annotations

from tests.eval.run_eval import run_eval


def test_retrieval_recall():
    """Mean recall@5 should be at least 0.6 against the golden set."""
    report = run_eval()
    assert report.total_questions > 0, "golden set is empty"
    assert report.mean_recall_at_5 >= 0.6, (
        f"recall@5 {report.mean_recall_at_5:.1%} below 60% threshold"
    )


def test_answer_faithfulness():
    """Mean keyword faithfulness should be at least 0.5."""
    report = run_eval()
    assert report.total_questions > 0, "golden set is empty"
    assert report.mean_faithfulness >= 0.5, (
        f"faithfulness {report.mean_faithfulness:.1%} below 50% threshold"
    )
