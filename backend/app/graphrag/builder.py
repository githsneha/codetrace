"""Extracts Knowledge Graph nodes and relationships from AST-parsed source files."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Dict, List, Set, Tuple

from app.parsing.models import ParsedFile


def _gid(repo_id: str, prefix: str, key: str) -> str:
    return hashlib.sha1(f"{repo_id}:{prefix}:{key}".encode("utf-8")).hexdigest()[:20]


def _resolve_import_to_file(imp: str, file_path: str, file_lookup: Dict[str, str]) -> str | None:
    """Resolve an import string to an internal repository file path when possible."""
    cleaned = imp.strip().strip("'\"")
    if not cleaned:
        return None

    # Handle relative Python/JS imports
    base_dir = Path(file_path).parent
    if cleaned.startswith("."):
        dots = len(cleaned) - len(cleaned.lstrip("."))
        rest = cleaned.lstrip(".")
        target_dir = base_dir
        if cleaned.startswith("./") or cleaned.startswith("../"):
            target_path = (base_dir / cleaned).as_posix()
        else:
            for _ in range(max(0, dots - 1)):
                target_dir = target_dir.parent
            target_path = (target_dir / rest.replace(".", "/")).as_posix() if rest else target_dir.as_posix()
    else:
        target_path = cleaned.replace(".", "/").replace("::", "/")

    # Normalize ../ segments
    norm_parts: List[str] = []
    for part in target_path.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            if norm_parts:
                norm_parts.pop()
        else:
            norm_parts.append(part)
    norm = "/".join(norm_parts)

    candidates = [
        norm,
        f"{norm}.py",
        f"{norm}/__init__.py",
        f"{norm}.ts",
        f"{norm}.tsx",
        f"{norm}.js",
        f"{norm}.jsx",
        f"{norm}/index.ts",
        f"{norm}/index.js",
        f"{norm}.java",
        f"{norm}.go",
        f"{norm}.rs",
        f"{norm}.cpp",
        f"{norm}.hpp",
        f"{norm}.h",
    ]
    for c in candidates:
        if c in file_lookup:
            return file_lookup[c]

    # Suffix match for Java packages / Python src-layout imports
    if len(norm) >= 4:
        for known_path in file_lookup:
            stem_no_ext = known_path.rsplit(".", 1)[0]
            if stem_no_ext.endswith(norm):
                return known_path
    return None


def build_knowledge_graph(
    repo_id: str, session_id: str, parsed_files: List[ParsedFile]
) -> Tuple[List[Dict], List[Dict]]:
    """Build deduplicated graph nodes and typed relationships for a repository.

    Node types: File, Module, Class, Function, Method, Import
    Edge types: CONTAINS, IMPORTS, CALLS, INHERITS, DEPENDS_ON
    """
    nodes: Dict[str, Dict] = {}
    edges: Dict[str, Dict] = {}

    def add_node(
        node_id: str,
        node_type: str,
        name: str,
        qualified_name: str,
        file_path: str = "",
        language: str = "",
        start_line: int = 0,
        end_line: int = 0,
        properties: Dict | None = None,
    ) -> None:
        if node_id not in nodes:
            nodes[node_id] = {
                "id": node_id,
                "repo_id": repo_id,
                "session_id": session_id,
                "node_type": node_type,
                "name": name,
                "qualified_name": qualified_name,
                "file_path": file_path,
                "language": language,
                "start_line": int(start_line),
                "end_line": int(end_line),
                "properties": properties or {},
            }

    def add_edge(source_id: str, target_id: str, rel_type: str, weight: float = 1.0) -> None:
        if source_id == target_id:
            return
        eid = _gid(repo_id, "edge", f"{source_id}:{rel_type}:{target_id}")
        if eid not in edges:
            edges[eid] = {
                "id": eid,
                "repo_id": repo_id,
                "session_id": session_id,
                "source_id": source_id,
                "target_id": target_id,
                "rel_type": rel_type,
                "weight": float(weight),
                "properties": {},
            }

    file_lookup: Dict[str, str] = {pf.file_path: pf.file_path for pf in parsed_files}
    file_node_ids: Dict[str, str] = {}
    symbols_by_name: Dict[str, List[str]] = {}
    class_node_ids: Dict[Tuple[str, str], str] = {}
    class_ids_by_name: Dict[str, List[str]] = {}

    # Pass 1: Files, Modules, Classes, Functions, Methods + CONTAINS edges
    for pf in parsed_files:
        fpath = pf.file_path
        fid = _gid(repo_id, "file", fpath)
        file_node_ids[fpath] = fid
        fname = fpath.rsplit("/", 1)[-1]
        add_node(
            fid,
            "File",
            fname,
            fpath,
            file_path=fpath,
            language=pf.language,
            start_line=1,
            end_line=max(1, pf.line_count),
            properties={"line_count": pf.line_count, "parser": pf.parser_used},
        )

        # Group top-level directory as a Module node
        parts = fpath.split("/")
        if len(parts) > 1:
            mod_path = "/".join(parts[:-1])
            mid = _gid(repo_id, "module", mod_path)
            add_node(mid, "Module", parts[-2], mod_path, file_path=mod_path, language=pf.language)
            add_edge(mid, fid, "CONTAINS")

        for sym in pf.symbols:
            ntype = {"class": "Class", "method": "Method", "function": "Function"}.get(sym.kind, "Function")
            sid = _gid(repo_id, ntype.lower(), sym.qualified_name)
            add_node(
                sid,
                ntype,
                sym.name,
                sym.qualified_name,
                file_path=fpath,
                language=pf.language,
                start_line=sym.start_line,
                end_line=sym.end_line,
                properties={"signature": sym.signature, "parent": sym.parent_name},
            )
            symbols_by_name.setdefault(sym.name, []).append(sid)

            if sym.kind == "class":
                class_node_ids[(fpath, sym.name)] = sid
                class_ids_by_name.setdefault(sym.name, []).append(sid)
                add_edge(fid, sid, "CONTAINS")
            elif sym.kind == "method" and sym.parent_name:
                parent_id = class_node_ids.get((fpath, sym.parent_name))
                add_edge(parent_id or fid, sid, "CONTAINS")
            else:
                add_edge(fid, sid, "CONTAINS")

    # Pass 2: IMPORTS, CALLS, INHERITS, DEPENDS_ON edges
    file_deps: Set[Tuple[str, str]] = set()
    for pf in parsed_files:
        fpath = pf.file_path
        fid = file_node_ids[fpath]

        for imp in pf.imports:
            resolved = _resolve_import_to_file(imp, fpath, file_lookup)
            if resolved and resolved in file_node_ids:
                tgt_fid = file_node_ids[resolved]
                add_edge(fid, tgt_fid, "IMPORTS")
                if (fid, tgt_fid) not in file_deps:
                    file_deps.add((fid, tgt_fid))
                    add_edge(fid, tgt_fid, "DEPENDS_ON", weight=0.9)
            else:
                # External module / import node (clean short label)
                imp_label = imp.split(" import ")[0].replace("from ", "").strip()[:80]
                if imp_label:
                    imp_id = _gid(repo_id, "import", imp_label)
                    add_node(imp_id, "Import", imp_label, imp_label, language=pf.language)
                    add_edge(fid, imp_id, "IMPORTS")

        # Symbol-level CALLS, INHERITS, and cross-file DEPENDS_ON
        for sym in pf.symbols:
            ntype = {"class": "Class", "method": "Method", "function": "Function"}.get(sym.kind, "Function")
            sid = _gid(repo_id, ntype.lower(), sym.qualified_name)

            for base in sym.inherits:
                for base_id in class_ids_by_name.get(base, [])[:3]:
                    add_edge(sid, base_id, "INHERITS")
                    base_file = nodes[base_id]["file_path"]
                    if base_file and base_file != fpath and base_file in file_node_ids:
                        add_edge(fid, file_node_ids[base_file], "DEPENDS_ON", weight=0.8)

            for callee in sym.calls:
                targets = symbols_by_name.get(callee)
                if not targets:
                    continue
                # Prefer same-file target when unambiguous, else link top matches
                same_file = [t for t in targets if nodes[t]["file_path"] == fpath]
                chosen = same_file[:2] if same_file else targets[:3]
                for tid in chosen:
                    add_edge(sid, tid, "CALLS")
                    tgt_file = nodes[tid]["file_path"]
                    if tgt_file and tgt_file != fpath:
                        # Function/method depends on cross-file target
                        add_edge(sid, tid, "DEPENDS_ON", weight=0.7)
                        if tgt_file in file_node_ids and (fid, file_node_ids[tgt_file]) not in file_deps:
                            file_deps.add((fid, file_node_ids[tgt_file]))
                            add_edge(fid, file_node_ids[tgt_file], "DEPENDS_ON", weight=0.6)

    return list(nodes.values()), list(edges.values())
