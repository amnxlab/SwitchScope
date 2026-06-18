"""Engineering-aware chunker.

- Token-based chunking (tiktoken cl100k_base), 600 tok target + 100 tok overlap.
- Never splits mid-table (markdown/pipe-delimited blocks are kept whole).
- Preserves section header in each chunk's metadata.
- Parent-document retrieval: small chunk (600 tok) for retrieval + larger parent
  passage (~1500 tok surrounding context) stored as `parent_text` in metadata.
"""
from __future__ import annotations

import hashlib
from typing import Iterable

import tiktoken

from app.config import Settings
from app.schemas import Chunk, ExtractedPage


_TABLE_ROW_PREFIXES = {"|", "+---", "+==="}


def _is_table_line(line: str) -> bool:
    s = line.lstrip()
    return s.startswith("|") or s.startswith("+--") or s.startswith("==")


def _split_preserving_tables(text: str, max_tokens: int, enc) -> list[str]:
    """Greedy line-buffer splitter that keeps table blocks intact."""
    lines = text.splitlines()
    blocks: list[str] = []
    current: list[str] = []
    current_tokens = 0

    def flush() -> None:
        nonlocal current, current_tokens
        if current:
            blocks.append("\n".join(current).strip())
            current = []
            current_tokens = 0

    i = 0
    while i < len(lines):
        line = lines[i]
        line_tokens = len(enc.encode(line))

        if _is_table_line(line):
            # Gather the entire table block
            table_lines = [line]
            j = i + 1
            while j < len(lines) and _is_table_line(lines[j]):
                table_lines.append(lines[j])
                j += 1
            table_text = "\n".join(table_lines)
            table_tokens = len(enc.encode(table_text))
            # If table alone > max, keep it whole anyway (rule: never split mid-table)
            if current_tokens + table_tokens > max_tokens:
                flush()
            current.append(table_text)
            current_tokens += table_tokens
            if current_tokens >= max_tokens:
                flush()
            i = j
            continue

        if current_tokens + line_tokens > max_tokens:
            flush()
        current.append(line)
        current_tokens += line_tokens
        if current_tokens >= max_tokens:
            flush()
        i += 1

    flush()
    return [b for b in blocks if b]


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _build_parent_text(blocks: list[str], idx: int, parent_tokens: int, enc) -> str:
    """Gather surrounding blocks until parent_tokens is reached."""
    out: list[str] = [blocks[idx]]
    used = len(enc.encode(blocks[idx]))
    lo, hi = idx - 1, idx + 1
    while used < parent_tokens and (lo >= 0 or hi < len(blocks)):
        if lo >= 0 and used < parent_tokens:
            t = blocks[lo]
            out.insert(0, t)
            used += len(enc.encode(t))
            lo -= 1
        if hi < len(blocks) and used < parent_tokens:
            t = blocks[hi]
            out.append(t)
            used += len(enc.encode(t))
            hi += 1
    return "\n\n".join(out)


def chunk_pages(
    pages: Iterable[ExtractedPage],
    settings: Settings,
) -> list[Chunk]:
    enc = tiktoken.get_encoding("cl100k_base")
    max_tokens = settings.chunk_size_tokens
    overlap_tokens = settings.chunk_overlap_tokens
    parent_tokens = settings.parent_chunk_tokens

    chunks: list[Chunk] = []
    for page in pages:
        blocks = _split_preserving_tables(page.text, max_tokens, enc)
        if not blocks:
            continue

        # Apply overlap by sliding window of token-sized slices within blocks
        for idx, block in enumerate(blocks):
            block_tokens = len(enc.encode(block))
            if block_tokens <= max_tokens:
                sub_blocks = [block]
            else:
                # Fallback: hard-split very large block (e.g., giant table) by tokens
                ids = enc.encode(block)
                sub_blocks = []
                step = max_tokens - overlap_tokens
                for s in range(0, len(ids), step):
                    piece_ids = ids[s : s + max_tokens]
                    if not piece_ids:
                        break
                    sub_blocks.append(enc.decode(piece_ids))
                    if s + max_tokens >= len(ids):
                        break

            for ci, sub in enumerate(sub_blocks):
                global_ci = len(chunks)
                parent = _build_parent_text(blocks, idx, parent_tokens, enc)
                chunk = Chunk(
                    text=sub,
                    parent_text=parent,
                    content_hash=_content_hash(sub),
                    metadata={
                        "file_name": page.source_file,
                        "doc_type": page.doc_type,
                        "page_number": page.page_number,
                        "section": page.section,
                        "chunk_index": global_ci,
                        "content_hash": _content_hash(sub),
                        "project": page.project,
                        **{k: v for k, v in page.extra_metadata.items()
                           if isinstance(v, (str, int, float, bool))},
                    },
                )
                chunks.append(chunk)
    return chunks
