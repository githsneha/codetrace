"""File filtering, language detection, binary/secret exclusion, and safe ZIP extraction."""

from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.core.security import resolve_safe_path

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "venv",
    ".venv",
    "env",
    ".env",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "out",
    "target",
    "bin",
    "obj",
    "coverage",
    ".idea",
    ".vscode",
    "vendor",
    "bower_components",
    ".gradle",
    "Pods",
    "egg-info",
}

SENSITIVE_FILE_NAMES = {
    ".env",
    ".env.local",
    ".env.development",
    ".env.production",
    ".env.staging",
    ".env.test",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
    "credentials.json",
    "secrets.json",
    "service-account.json",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "htpasswd",
    ".htpasswd",
}

SENSITIVE_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".crt",
    ".cer",
    ".der",
}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".svg",
    ".mp3", ".mp4", ".wav", ".avi", ".mov", ".mkv", ".flac",
    ".zip", ".tar", ".gz", ".bz2", ".7z", ".rar", ".whl",
    ".exe", ".dll", ".so", ".dylib", ".class", ".pyc", ".pyo", ".o", ".a",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".db", ".sqlite", ".sqlite3", ".bin", ".dat", ".woff", ".woff2", ".ttf", ".eot",
    ".lock",
}

IGNORED_LOCK_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "composer.lock",
    "Gemfile.lock",
}

EXTENSION_TO_LANGUAGE: Dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".swift": "swift",
    ".scala": "scala",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".sql": "sql",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".md": "markdown",
    ".mdx": "markdown",
    ".rst": "rst",
    ".txt": "text",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".proto": "protobuf",
}

SPECIAL_FILENAMES = {
    "Dockerfile": "dockerfile",
    "Makefile": "makefile",
    "docker-compose.yml": "yaml",
    "docker-compose.yaml": "yaml",
    "requirements.txt": "text",
    "README.md": "markdown",
}


def detect_language(path: Path) -> Optional[str]:
    if path.name in SPECIAL_FILENAMES:
        return SPECIAL_FILENAMES[path.name]
    ext = path.suffix.lower()
    return EXTENSION_TO_LANGUAGE.get(ext)


def is_ignored_dir(name: str) -> bool:
    if name in IGNORED_DIRS:
        return True
    if name.endswith(".egg-info"):
        return True
    return False


def is_sensitive_file(path: Path) -> bool:
    name_lower = path.name.lower()
    if name_lower in SENSITIVE_FILE_NAMES:
        return True
    if name_lower.startswith(".env.") and name_lower != ".env.example":
        return True
    if path.suffix.lower() in SENSITIVE_EXTENSIONS:
        return True
    return False


def is_binary_bytes(sample: bytes) -> bool:
    if not sample:
        return False
    if b"\x00" in sample:
        return True
    text_chars = bytearray({7, 8, 9, 10, 12, 13, 27} | set(range(0x20, 0x100)) - {0x7F})
    non_text = sample.translate(None, text_chars)
    return float(len(non_text)) / len(sample) > 0.30


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    max_extracted_bytes: int = 200 * 1024 * 1024,
    max_file_bytes: int = 512 * 1024,
    max_files: int = 5000,
) -> Tuple[int, int]:
    """Safely extract a ZIP archive protecting against zip-slip, zip-bombs, and symlinks.

    Returns (extracted_files, skipped_files).
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    total_extracted = 0
    extracted_count = 0
    skipped_count = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > max_files * 3:
            raise ValueError(f"ZIP contains too many entries ({len(infos)}).")

        # Detect single top-level wrapper folder (common in GitHub archives),
        # never stripping relative/traversal segments like '.' or '..'.
        top_levels = set()
        for info in infos:
            parts = info.filename.replace("\\", "/").split("/")
            if parts and parts[0]:
                top_levels.add(parts[0])
        single_top = next(iter(top_levels)) if len(top_levels) == 1 else ""
        strip_prefix = f"{single_top}/" if (single_top and single_top not in {".", ".."}) else ""

        for info in infos:
            if info.is_dir():
                continue

            # Reject symlinks
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == 0o120000:
                skipped_count += 1
                continue

            raw_name = info.filename.replace("\\", "/")
            if strip_prefix and raw_name.startswith(strip_prefix):
                raw_name = raw_name[len(strip_prefix):]
            if not raw_name or raw_name.startswith("__MACOSX/"):
                skipped_count += 1
                continue

            parts = [p for p in raw_name.split("/") if p and p != "."]
            if not parts or any(p == ".." for p in parts):
                raise ValueError(f"Unsafe path in ZIP archive: {info.filename}")

            if any(is_ignored_dir(p) for p in parts[:-1]):
                skipped_count += 1
                continue

            p = Path(*parts)
            if is_sensitive_file(p) or p.name in IGNORED_LOCK_FILES or p.suffix.lower() in BINARY_EXTENSIONS:
                skipped_count += 1
                continue

            if info.file_size > max_file_bytes:
                skipped_count += 1
                continue

            # Zip-bomb compression ratio guard
            if info.compress_size > 0 and (info.file_size / info.compress_size) > 100 and info.file_size > 1_000_000:
                raise ValueError(f"Suspicious compression ratio detected for {info.filename}")

            total_extracted += info.file_size
            if total_extracted > max_extracted_bytes:
                raise ValueError("Extracted archive exceeds maximum allowed repository size.")

            target_path = resolve_safe_path(dest_dir, "/".join(parts))
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                written = 0
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_file_bytes:
                        dst.close()
                        target_path.unlink(missing_ok=True)
                        skipped_count += 1
                        break
                    dst.write(chunk)
                else:
                    extracted_count += 1

            if extracted_count >= max_files:
                break

    return extracted_count, skipped_count


def collect_source_files(
    repo_dir: Path,
    max_file_bytes: int = 512 * 1024,
    max_files: int = 3000,
) -> List[Dict[str, object]]:
    """Walk repo directory and return metadata + text content for valid source files."""
    collected: List[Dict[str, object]] = []
    repo_resolved = repo_dir.resolve()

    for root, dirs, files in os.walk(repo_resolved):
        dirs[:] = sorted(d for d in dirs if not is_ignored_dir(d))
        for fname in sorted(files):
            if len(collected) >= max_files:
                return collected

            fpath = Path(root) / fname
            if fpath.is_symlink():
                continue
            rel = fpath.relative_to(repo_resolved).as_posix()

            if is_sensitive_file(fpath) or fname in IGNORED_LOCK_FILES:
                continue
            if fpath.suffix.lower() in BINARY_EXTENSIONS:
                continue

            lang = detect_language(fpath)
            if not lang:
                continue

            try:
                stat = fpath.stat()
                if stat.st_size == 0 or stat.st_size > max_file_bytes:
                    continue
                raw = fpath.read_bytes()
            except OSError:
                continue

            if is_binary_bytes(raw[:4096]):
                continue

            content = raw.decode("utf-8", errors="replace")
            line_count = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
            sha = hashlib.sha256(raw).hexdigest()

            collected.append(
                {
                    "path": rel,
                    "language": lang,
                    "size_bytes": len(raw),
                    "line_count": line_count,
                    "sha256": sha,
                    "content": content,
                }
            )

    return collected
