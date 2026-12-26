"""AST-based code parser using Tree-sitter with Python AST enrichment."""

from __future__ import annotations

import ast
import logging
import re
from typing import Dict, List, Optional, Set, Tuple

from app.parsing.models import ParsedFile, ParsedSymbol

logger = logging.getLogger(__name__)

# Lazily loaded Tree-sitter language objects
_TS_PARSERS: Dict[str, object] = {}
_TS_LOADED = False


def _init_tree_sitter() -> None:
    global _TS_LOADED
    if _TS_LOADED:
        return
    _TS_LOADED = True
    try:
        from tree_sitter import Language, Parser  # type: ignore
    except Exception as exc:
        logger.warning("Tree-sitter unavailable (%s); falling back to Python AST/regex.", exc)
        return

    loaders = [
        ("python", "tree_sitter_python", "language"),
        ("javascript", "tree_sitter_javascript", "language"),
        ("typescript", "tree_sitter_typescript", "language_typescript"),
        ("tsx", "tree_sitter_typescript", "language_tsx"),
        ("java", "tree_sitter_java", "language"),
        ("cpp", "tree_sitter_cpp", "language"),
        ("c", "tree_sitter_cpp", "language"),
        ("go", "tree_sitter_go", "language"),
        ("rust", "tree_sitter_rust", "language"),
    ]
    for lang_key, module_name, fn_name in loaders:
        try:
            mod = __import__(module_name)
            lang_ptr = getattr(mod, fn_name)()
            ts_lang = Language(lang_ptr)
            try:
                parser = Parser(ts_lang)
            except TypeError:
                parser = Parser()
                parser.set_language(ts_lang)
            _TS_PARSERS[lang_key] = parser
        except Exception as exc:
            logger.debug("Could not load Tree-sitter grammar for %s: %s", lang_key, exc)


def _node_text(node, source_bytes: bytes) -> str:
    return source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _extract_calls_ts(node, source_bytes: bytes, lang: str) -> List[str]:
    calls: Set[str] = set()
    call_types = {
        "python": {"call"},
        "javascript": {"call_expression", "new_expression"},
        "typescript": {"call_expression", "new_expression"},
        "tsx": {"call_expression", "new_expression"},
        "java": {"method_invocation", "object_creation_expression"},
        "cpp": {"call_expression"},
        "c": {"call_expression"},
        "go": {"call_expression"},
        "rust": {"call_expression"},
    }.get(lang, {"call_expression", "call"})

    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.type in call_types:
            callee = None
            if lang == "java" and cur.type == "method_invocation":
                name_node = cur.child_by_field_name("name")
                if name_node is not None:
                    callee = _node_text(name_node, source_bytes)
            elif lang == "java" and cur.type == "object_creation_expression":
                type_node = cur.child_by_field_name("type")
                if type_node is not None:
                    callee = _node_text(type_node, source_bytes)
            else:
                fn_node = cur.child_by_field_name("function") or cur.child_by_field_name("constructor")
                if fn_node is not None:
                    raw = _node_text(fn_node, source_bytes).strip()
                    # Keep the last identifier for attribute calls like self.auth.validate()
                    if "(" not in raw and len(raw) < 120:
                        callee = raw.split(".")[-1].split("::")[-1].split("->")[-1]
            if callee and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", callee):
                if callee not in {"if", "for", "while", "switch", "catch", "return", "print", "len", "str", "int", "list", "dict", "set", "range", "super", "require"}:
                    calls.add(callee)
        stack.extend(cur.children)
    return sorted(calls)[:60]


def _extract_imports_ts(root, source_bytes: bytes, lang: str) -> List[str]:
    imports: Set[str] = set()
    stack = [root]
    while stack:
        cur = stack.pop()
        t = cur.type
        if lang in {"javascript", "typescript", "tsx"} and t == "import_statement":
            src = cur.child_by_field_name("source")
            if src is not None:
                imports.add(_node_text(src, source_bytes).strip(" '\"`"))
        elif lang in {"javascript", "typescript", "tsx"} and t == "call_expression":
            fn = cur.child_by_field_name("function")
            if fn and _node_text(fn, source_bytes) == "require":
                args = cur.child_by_field_name("arguments")
                if args and args.named_child_count > 0:
                    arg = _node_text(args.named_children[0], source_bytes).strip(" '\"`")
                    if arg:
                        imports.add(arg)
        elif lang == "java" and t == "import_declaration":
            txt = _node_text(cur, source_bytes)
            txt = txt.replace("import", "").replace("static", "").replace(";", "").strip()
            if txt:
                imports.add(txt)
        elif lang in {"cpp", "c"} and t == "preproc_include":
            path_node = cur.child_by_field_name("path")
            if path_node is not None:
                imports.add(_node_text(path_node, source_bytes).strip(' "<>'))
        elif lang == "go" and t == "import_spec":
            path_node = cur.child_by_field_name("path")
            if path_node is not None:
                imports.add(_node_text(path_node, source_bytes).strip(' "`'))
        elif lang == "rust" and t == "use_declaration":
            txt = _node_text(cur, source_bytes).replace("use", "", 1).replace(";", "").strip()
            if txt:
                imports.add(txt)
        elif lang == "python" and t in {"import_statement", "import_from_statement"}:
            txt = _node_text(cur, source_bytes).strip()
            imports.add(txt[:160])
        else:
            stack.extend(cur.children)
    return sorted(imports)[:120]


def _extract_python_ast(file_path: str, content: str) -> Optional[ParsedFile]:
    """Use Python's built-in AST for highly accurate symbols, docstrings, calls, and inheritance."""
    try:
        tree = ast.parse(content, filename=file_path)
    except SyntaxError:
        return None

    lines = content.splitlines()
    imports: Set[str] = set()
    symbols: List[ParsedSymbol] = []
    module_calls: Set[str] = set()

    def _call_name(call_node: ast.Call) -> Optional[str]:
        func = call_node.func
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
        return None

    def _collect_calls(node: ast.AST) -> List[str]:
        found: Set[str] = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                name = _call_name(child)
                if name and name not in {"print", "len", "str", "int", "float", "bool", "list", "dict", "set", "tuple", "range", "isinstance", "getattr", "setattr", "hasattr", "enumerate", "zip", "super", "type"}:
                    found.add(name)
        return sorted(found)[:60]

    def _sig_line(start_line: int) -> str:
        if 1 <= start_line <= len(lines):
            return lines[start_line - 1].strip()[:200]
        return ""

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = ("." * node.level) + (node.module or "")
            if mod:
                imports.add(mod)
        elif isinstance(node, ast.ClassDef):
            bases = []
            for b in node.bases:
                if isinstance(b, ast.Name):
                    bases.append(b.id)
                elif isinstance(b, ast.Attribute):
                    bases.append(b.attr)
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            code = "\n".join(lines[start - 1 : end])
            doc = ast.get_docstring(node) or ""
            class_calls = _collect_calls(node)
            symbols.append(
                ParsedSymbol(
                    name=node.name,
                    qualified_name=f"{file_path}::{node.name}",
                    kind="class",
                    file_path=file_path,
                    language="python",
                    start_line=start,
                    end_line=end,
                    signature=_sig_line(start),
                    docstring=doc[:500],
                    calls=class_calls,
                    inherits=bases,
                    code=code,
                )
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    ms = item.lineno
                    me = getattr(item, "end_lineno", ms) or ms
                    mcode = "\n".join(lines[ms - 1 : me])
                    mdoc = ast.get_docstring(item) or ""
                    symbols.append(
                        ParsedSymbol(
                            name=item.name,
                            qualified_name=f"{file_path}::{node.name}.{item.name}",
                            kind="method",
                            file_path=file_path,
                            language="python",
                            start_line=ms,
                            end_line=me,
                            parent_name=node.name,
                            signature=_sig_line(ms),
                            docstring=mdoc[:500],
                            calls=_collect_calls(item),
                            code=mcode,
                        )
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            code = "\n".join(lines[start - 1 : end])
            doc = ast.get_docstring(node) or ""
            symbols.append(
                ParsedSymbol(
                    name=node.name,
                    qualified_name=f"{file_path}::{node.name}",
                    kind="function",
                    file_path=file_path,
                    language="python",
                    start_line=start,
                    end_line=end,
                    signature=_sig_line(start),
                    docstring=doc[:500],
                    calls=_collect_calls(node),
                    code=code,
                )
            )
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            cn = _call_name(node.value)
            if cn:
                module_calls.add(cn)

    return ParsedFile(
        file_path=file_path,
        language="python",
        line_count=len(lines),
        imports=sorted(imports)[:120],
        symbols=symbols,
        module_calls=sorted(module_calls)[:40],
        parser_used="python_ast+tree_sitter",
    )


def _walk_ts_symbols(
    node,
    source_bytes: bytes,
    lines: List[str],
    file_path: str,
    lang: str,
    parent_class: str,
    out: List[ParsedSymbol],
) -> None:
    t = node.type

    # Class / struct / interface / impl
    class_types = {
        "class_declaration",
        "class_definition",
        "class_specifier",
        "interface_declaration",
        "struct_specifier",
        "struct_item",
        "impl_item",
        "type_declaration",
    }
    func_types = {
        "function_declaration",
        "function_definition",
        "generator_function_declaration",
        "method_declaration",
        "method_definition",
        "function_item",
        "constructor_declaration",
    }

    if t in class_types:
        name_node = node.child_by_field_name("name") or node.child_by_field_name("type")
        name = _node_text(name_node, source_bytes).strip() if name_node else ""
        if name and re.match(r"^[A-Za-z_][A-Za-z0-9_<>:]*$", name):
            start = node.start_point[0] + 1
            end = node.end_point[0] + 1
            inherits: List[str] = []
            # Best-effort superclass / implements extraction
            for child in node.children:
                if child.type in {"class_heritage", "superclass", "super_interfaces", "base_class_clause", "argument_list"}:
                    txt = _node_text(child, source_bytes)
                    for m in re.findall(r"\b(?:extends|implements|:)?\s*([A-Z][A-Za-z0-9_]*)\b", txt):
                        if m != name and m not in {"extends", "implements"}:
                            inherits.append(m)
            code = "\n".join(lines[start - 1 : end])
            sig = lines[start - 1].strip()[:200] if 1 <= start <= len(lines) else ""
            out.append(
                ParsedSymbol(
                    name=name,
                    qualified_name=f"{file_path}::{name}",
                    kind="class",
                    file_path=file_path,
                    language=lang,
                    start_line=start,
                    end_line=end,
                    signature=sig,
                    calls=_extract_calls_ts(node, source_bytes, lang),
                    inherits=sorted(set(inherits))[:10],
                    code=code,
                )
            )
            for child in node.children:
                _walk_ts_symbols(child, source_bytes, lines, file_path, lang, name, out)
            return

    if t in func_types:
        name_node = node.child_by_field_name("name")
        if name_node is None and lang in {"cpp", "c"}:
            decl = node.child_by_field_name("declarator")
            if decl is not None:
                inner = decl.child_by_field_name("declarator")
                name_node = inner if inner is not None else decl
        name = _node_text(name_node, source_bytes).strip() if name_node else ""
        # Strip C++ params if declarator was grabbed
        name = re.split(r"[(\s]", name)[0].split("::")[-1]
        if name and re.match(r"^[A-Za-z_~][A-Za-z0-9_]*$", name):
            start = node.start_point[0] + 1
            end = node.end_point[0] + 1
            code = "\n".join(lines[start - 1 : end])
            sig = lines[start - 1].strip()[:200] if 1 <= start <= len(lines) else ""
            kind = "method" if parent_class else "function"
            qname = f"{file_path}::{parent_class}.{name}" if parent_class else f"{file_path}::{name}"
            out.append(
                ParsedSymbol(
                    name=name,
                    qualified_name=qname,
                    kind=kind,
                    file_path=file_path,
                    language=lang,
                    start_line=start,
                    end_line=end,
                    parent_name=parent_class,
                    signature=sig,
                    calls=_extract_calls_ts(node, source_bytes, lang),
                    code=code,
                )
            )
            return

    # Arrow functions assigned to const/let/var in JS/TS: const foo = (...) => { ... }
    if lang in {"javascript", "typescript", "tsx"} and t == "variable_declarator":
        name_node = node.child_by_field_name("name")
        value_node = node.child_by_field_name("value")
        if name_node and value_node and value_node.type in {"arrow_function", "function_expression", "function"}:
            name = _node_text(name_node, source_bytes).strip()
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                start = node.start_point[0] + 1
                end = node.end_point[0] + 1
                code = "\n".join(lines[start - 1 : end])
                sig = lines[start - 1].strip()[:200] if 1 <= start <= len(lines) else ""
                out.append(
                    ParsedSymbol(
                        name=name,
                        qualified_name=f"{file_path}::{name}",
                        kind="function",
                        file_path=file_path,
                        language=lang,
                        start_line=start,
                        end_line=end,
                        parent_name=parent_class,
                        signature=sig,
                        calls=_extract_calls_ts(value_node, source_bytes, lang),
                        code=code,
                    )
                )
                return

    for child in node.children:
        _walk_ts_symbols(child, source_bytes, lines, file_path, lang, parent_class, out)


def _extract_regex_fallback(file_path: str, language: str, content: str) -> ParsedFile:
    """Lightweight structural parser for languages without an installed Tree-sitter grammar."""
    lines = content.splitlines()
    imports: Set[str] = set()
    symbols: List[ParsedSymbol] = []

    imp_patterns = [
        re.compile(r"^\s*(?:import|from)\s+([A-Za-z0-9_./'\"]+)"),
        re.compile(r"^\s*#include\s+[<\"]([^>\"]+)[>\"]"),
        re.compile(r"^\s*use\s+([A-Za-z0-9_:\\]+)"),
        re.compile(r"^\s*require\s+['\"]([^'\"]+)['\"]"),
    ]
    def_pattern = re.compile(
        r"^\s*(?:export\s+)?(?:public|private|protected|static|async|def|func|fn|function|class|interface|struct)\s+"
        r"(?:class|interface|struct|function|def|fn|func)?\s*([A-Za-z_][A-Za-z0-9_]*)"
    )

    for idx, line in enumerate(lines, start=1):
        for pat in imp_patterns:
            m = pat.match(line)
            if m:
                imports.add(m.group(1).strip("'\""))
        m = def_pattern.match(line)
        if m:
            name = m.group(1)
            is_class = bool(re.search(r"\b(class|interface|struct)\b", line))
            end_idx = min(idx + 30, len(lines))
            symbols.append(
                ParsedSymbol(
                    name=name,
                    qualified_name=f"{file_path}::{name}",
                    kind="class" if is_class else "function",
                    file_path=file_path,
                    language=language,
                    start_line=idx,
                    end_line=end_idx,
                    signature=line.strip()[:200],
                    code="\n".join(lines[idx - 1 : end_idx]),
                )
            )

    return ParsedFile(
        file_path=file_path,
        language=language,
        line_count=len(lines),
        imports=sorted(imports)[:80],
        symbols=symbols,
        parser_used="regex_fallback",
    )


def parse_source_file(file_path: str, language: str, content: str) -> ParsedFile:
    """Parse a source file into structured symbols, imports, and call edges."""
    _init_tree_sitter()

    # For Python, combine Python AST accuracy (fallback to Tree-sitter on syntax errors)
    if language == "python":
        py_res = _extract_python_ast(file_path, content)
        if py_res is not None:
            return py_res

    parser = _TS_PARSERS.get(language)
    if parser is not None:
        try:
            source_bytes = content.encode("utf-8", errors="replace")
            tree = parser.parse(source_bytes)  # type: ignore[attr-defined]
            root = tree.root_node
            lines = content.splitlines()
            imports = _extract_imports_ts(root, source_bytes, language)
            symbols: List[ParsedSymbol] = []
            _walk_ts_symbols(root, source_bytes, lines, file_path, language, "", symbols)
            return ParsedFile(
                file_path=file_path,
                language=language,
                line_count=len(lines),
                imports=imports,
                symbols=symbols,
                parser_used=f"tree_sitter:{language}",
            )
        except Exception as exc:
            logger.debug("Tree-sitter parse failed for %s (%s); using fallback.", file_path, exc)

    return _extract_regex_fallback(file_path, language, content)


def get_available_parsers() -> List[str]:
    _init_tree_sitter()
    return sorted(["python_ast"] + [f"tree_sitter:{k}" for k in _TS_PARSERS.keys()])
