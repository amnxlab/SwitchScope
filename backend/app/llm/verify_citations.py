"""Citation verification post-check.

Parses `File: ... | Section: ... | Page: ... | Excerpt: ...` citations from
the LLM answer and verifies each excerpt is a fuzzy substring of a retrieved
chunk from that file. Hallucinated citations are dropped; the answer is
flagged with [unverified] if any citations fail verification.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.schemas import Citation, RetrievedChunk


CITATION_RE = re.compile(
    r"File:\s*(?P<file>[^|]+?)\s*\|\s*"
    r"Section:\s*(?P<section>[^|]*?)\s*\|\s*"
    r"Page:\s*(?P<page>\d+|\?|\s*?)\s*\|\s*"
    r"Excerpt:\s*(?P<excerpt>.+?)\s*$",
    re.MULTILINE,
)


@dataclass
class VerificationResult:
    answer: str
    citations: list[Citation] = field(default_factory=list)
    verified: bool = True
    dropped: list[Citation] = field(default_factory=list)


def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _fuzzy_contains(haystack: str, needle: str, threshold: float = 0.85) -> bool:
    """True if `needle` is a substring of `haystack` (after normalization),
    or if a near-match substring of the same length has similarity >= threshold.
    """
    h = _normalize(haystack)
    n = _normalize(needle)
    if not n:
        return True
    if n in h:
        return True
    if len(n) > len(h):
        # Compare against the full haystack
        ratio = _similarity(h, n)
        return ratio >= threshold
    # Sliding window to find best matching substring
    best = 0.0
    window = len(n)
    step = max(1, window // 4)
    for i in range(0, len(h) - window + 1, step):
        candidate = h[i : i + window]
        ratio = _similarity(candidate, n)
        if ratio > best:
            best = ratio
            if best >= threshold:
                return True
    return best >= threshold


def _similarity(a: str, b: str) -> float:
    """Cheap similarity ratio (difflib.SequenceMatcher)."""
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a, b).ratio()


def _extract_excerpts_from_chunks(chunks: list[RetrievedChunk]) -> dict[str, list[str]]:
    """Group chunk texts by file_name for verification lookup."""
    by_file: dict[str, list[str]] = {}
    for c in chunks:
        # Include both the chunk text and parent_text as valid sources
        by_file.setdefault(c.file_name, []).append(c.text)
        if c.parent_text:
            by_file.setdefault(c.file_name, []).append(c.parent_text)
    return by_file


def parse_citations(answer: str) -> list[Citation]:
    citations: list[Citation] = []
    for m in CITATION_RE.finditer(answer):
        page_str = m.group("page").strip()
        try:
            page = int(page_str)
        except ValueError:
            page = 0
        citations.append(
            Citation(
                file_name=m.group("file").strip(),
                section=m.group("section").strip(),
                page_number=page,
                excerpt=m.group("excerpt").strip(),
                verified=True,
            )
        )
    return citations


def verify(
    answer: str,
    retrieved_chunks: list[RetrievedChunk],
) -> VerificationResult:
    """Verify all citations in the answer against the retrieved chunks."""
    citations = parse_citations(answer)
    if not citations:
        return VerificationResult(answer=answer, citations=[], verified=True)

    sources_by_file = _extract_excerpts_from_chunks(retrieved_chunks)
    verified: list[Citation] = []
    dropped: list[Citation] = []

    for cite in citations:
        candidates = sources_by_file.get(cite.file_name, [])
        # Also check across all files if exact file match is empty
        if not candidates:
            candidates = [t for texts in sources_by_file.values() for t in texts]
        ok = any(_fuzzy_contains(text, cite.excerpt) for text in candidates)
        if ok:
            cite.verified = True
            verified.append(cite)
        else:
            cite.verified = False
            dropped.append(cite)

    all_ok = len(dropped) == 0
    # If some citations were dropped, annotate the answer
    final_answer = answer
    if dropped and not all_ok:
        final_answer = answer + "\n\n[unverified] " + ", ".join(
            c.file_name for c in dropped
        )

    return VerificationResult(
        answer=final_answer,
        citations=verified,
        verified=all_ok,
        dropped=dropped,
    )
