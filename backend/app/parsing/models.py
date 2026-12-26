"""Dataclasses representing parsed source files, symbols, imports, and code chunks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class ParsedSymbol:
    name: str
    qualified_name: str
    kind: str  # class | function | method
    file_path: str
    language: str
    start_line: int
    end_line: int
    parent_name: str = ""
    signature: str = ""
    docstring: str = ""
    calls: List[str] = field(default_factory=list)
    inherits: List[str] = field(default_factory=list)
    code: str = ""


@dataclass
class ParsedFile:
    file_path: str
    language: str
    line_count: int
    imports: List[str] = field(default_factory=list)
    symbols: List[ParsedSymbol] = field(default_factory=list)
    module_calls: List[str] = field(default_factory=list)
    parser_used: str = "generic"


@dataclass
class CodeChunk:
    chunk_id: str
    file_path: str
    language: str
    symbol_name: str
    class_name: str
    chunk_type: str  # function | class | method | module | window
    start_line: int
    end_line: int
    content: str
    enriched_text: str
    token_estimate: int
