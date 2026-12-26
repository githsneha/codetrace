"""AST-aware semantic code chunker preserving file paths, symbols, and line numbers."""

from __future__ import annotations

import hashlib
from typing import List, Tuple

from app.parsing.models import CodeChunk, ParsedFile, ParsedSymbol

MAX_CHUNK_LINES = 140
WINDOW_LINES = 100
WINDOW_OVERLAP = 20


def _make_chunk_id(repo_id: str, file_path: str, start_line: int, end_line: int, symbol: str) -> str:
    raw = f"{repo_id}:{file_path}:{start_line}:{end_line}:{symbol}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _enrich(
    file_path: str,
    language: str,
    symbol_name: str,
    class_name: str,
    chunk_type: str,
    imports: List[str],
    docstring: str,
    content: str,
) -> str:
    header_parts = [
        f"File: {file_path}",
        f"Language: {language}",
        f"Type: {chunk_type}",
    ]
    if class_name:
        header_parts.append(f"Class: {class_name}")
    if symbol_name:
        header_parts.append(f"Symbol: {symbol_name}")
    if imports:
        header_parts.append(f"Imports: {', '.join(imports[:15])}")
    if docstring:
        header_parts.append(f"Docstring: {docstring[:300]}")
    return "\n".join(header_parts) + "\n\n" + content


def _split_large_block(
    lines: List[str],
    base_start: int,
    max_lines: int = MAX_CHUNK_LINES,
    overlap: int = WINDOW_OVERLAP,
) -> List[Tuple[int, int, str]]:
    total = len(lines)
    if total <= max_lines:
        return [(base_start, base_start + total - 1, "\n".join(lines))]
    parts: List[Tuple[int, int, str]] = []
    idx = 0
    step = max(20, max_lines - overlap)
    while idx < total:
        end_idx = min(idx + max_lines, total)
        parts.append((base_start + idx, base_start + end_idx - 1, "\n".join(lines[idx:end_idx])))
        if end_idx >= total:
            break
        idx += step
    return parts


def chunk_parsed_file(repo_id: str, parsed: ParsedFile, raw_content: str) -> List[CodeChunk]:
    """Create semantic chunks anchored to AST symbols plus module context for uncovered lines."""
    lines = raw_content.splitlines()
    if not lines:
        return []

    chunks: List[CodeChunk] = []
    covered: List[bool] = [False] * (len(lines) + 1)

    # Prefer methods and top-level functions; emit class header/summary chunks separately
    for sym in parsed.symbols:
        start = max(1, sym.start_line)
        end = min(len(lines), max(start, sym.end_line))
        block_lines = lines[start - 1 : end]

        if sym.kind == "class":
            # For large classes, index the class header + docstring (methods get their own chunks)
            has_methods = any(s.kind == "method" and s.parent_name == sym.name for s in parsed.symbols)
            if has_methods and len(block_lines) > 45:
                header_end = min(end, start + 30)
                header_text = "\n".join(lines[start - 1 : header_end])
                cid = _make_chunk_id(repo_id, parsed.file_path, start, header_end, sym.name)
                chunks.append(
                    CodeChunk(
                        chunk_id=cid,
                        file_path=parsed.file_path,
                        language=parsed.language,
                        symbol_name=sym.name,
                        class_name=sym.name,
                        chunk_type="class",
                        start_line=start,
                        end_line=header_end,
                        content=header_text,
                        enriched_text=_enrich(
                            parsed.file_path,
                            parsed.language,
                            sym.name,
                            sym.name,
                            "class",
                            parsed.imports,
                            sym.docstring,
                            header_text,
                        ),
                        token_estimate=_estimate_tokens(header_text),
                    )
                )
                for ln in range(start, header_end + 1):
                    covered[ln] = True
                continue

        # Functions, methods, and compact classes
        class_name = sym.parent_name if sym.kind == "method" else (sym.name if sym.kind == "class" else "")
        for s_ln, e_ln, text in _split_large_block(block_lines, start):
            if not text.strip():
                continue
            cid = _make_chunk_id(repo_id, parsed.file_path, s_ln, e_ln, sym.qualified_name)
            chunks.append(
                CodeChunk(
                    chunk_id=cid,
                    file_path=parsed.file_path,
                    language=parsed.language,
                    symbol_name=sym.name,
                    class_name=class_name,
                    chunk_type=sym.kind,
                    start_line=s_ln,
                    end_line=e_ln,
                    content=text,
                    enriched_text=_enrich(
                        parsed.file_path,
                        parsed.language,
                        sym.name,
                        class_name,
                        sym.kind,
                        parsed.imports,
                        sym.docstring,
                        text,
                    ),
                    token_estimate=_estimate_tokens(text),
                )
            )
            for ln in range(s_ln, min(e_ln + 1, len(covered))):
                covered[ln] = True

    # Chunk uncovered module-level code (configs, imports, constants, scripts, markdown, etc.)
    if not chunks:
        for s_ln, e_ln, text in _split_large_block(lines, 1, max_lines=WINDOW_LINES, overlap=WINDOW_OVERLAP):
            if not text.strip():
                continue
            cid = _make_chunk_id(repo_id, parsed.file_path, s_ln, e_ln, "module")
            chunks.append(
                CodeChunk(
                    chunk_id=cid,
                    file_path=parsed.file_path,
                    language=parsed.language,
                    symbol_name="",
                    class_name="",
                    chunk_type="module" if s_ln == 1 and e_ln == len(lines) else "window",
                    start_line=s_ln,
                    end_line=e_ln,
                    content=text,
                    enriched_text=_enrich(
                        parsed.file_path,
                        parsed.language,
                        "",
                        "",
                        "module",
                        parsed.imports,
                        "",
                        text,
                    ),
                    token_estimate=_estimate_tokens(text),
                )
            )
    else:
        # Capture substantial uncovered module spans (e.g. routes, constants, top-level handlers)
        span_start = None
        for ln in range(1, len(lines) + 1):
            is_gap = not covered[ln] and bool(lines[ln - 1].strip())
            if is_gap and span_start is None:
                span_start = ln
            elif not is_gap and span_start is not None:
                if (ln - span_start) >= 6:
                    span_lines = lines[span_start - 1 : ln - 1]
                    for s_ln, e_ln, text in _split_large_block(span_lines, span_start, max_lines=WINDOW_LINES):
                        cid = _make_chunk_id(repo_id, parsed.file_path, s_ln, e_ln, "module_block")
                        chunks.append(
                            CodeChunk(
                                chunk_id=cid,
                                file_path=parsed.file_path,
                                language=parsed.language,
                                symbol_name="",
                                class_name="",
                                chunk_type="window",
                                start_line=s_ln,
                                end_line=e_ln,
                                content=text,
                                enriched_text=_enrich(
                                    parsed.file_path,
                                    parsed.language,
                                    "",
                                    "",
                                    "module_block",
                                    parsed.imports,
                                    "",
                                    text,
                                ),
                                token_estimate=_estimate_tokens(text),
                            )
                        )
                span_start = None
        if span_start is not None and (len(lines) + 1 - span_start) >= 6:
            span_lines = lines[span_start - 1 :]
            for s_ln, e_ln, text in _split_large_block(span_lines, span_start, max_lines=WINDOW_LINES):
                cid = _make_chunk_id(repo_id, parsed.file_path, s_ln, e_ln, "module_block")
                chunks.append(
                    CodeChunk(
                        chunk_id=cid,
                        file_path=parsed.file_path,
                        language=parsed.language,
                        symbol_name="",
                        class_name="",
                        chunk_type="window",
                        start_line=s_ln,
                        end_line=e_ln,
                        content=text,
                        enriched_text=_enrich(
                            parsed.file_path,
                            parsed.language,
                            "",
                            "",
                            "module_block",
                            parsed.imports,
                            "",
                            text,
                        ),
                        token_estimate=_estimate_tokens(text),
                    )
                )

    return chunks
