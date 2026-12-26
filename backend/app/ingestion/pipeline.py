"""End-to-end repository ingestion pipeline:
Extract/Clone -> Filter -> AST Parse -> Chunk -> SQLite -> Embed -> Qdrant -> Knowledge Graph.
"""

from __future__ import annotations

import json
import logging
import shutil
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from app.chunking.ast_chunker import chunk_parsed_file
from app.core.config import get_settings
from app.core.security import redact_secrets
from app.database.sqlite import get_db, utc_now
from app.embeddings.provider import get_embedder
from app.graphrag.builder import build_knowledge_graph
from app.graphrag.service import get_graph_service
from app.ingestion.file_filter import collect_source_files, safe_extract_zip
from app.ingestion.github_client import GitHubClient, parse_github_url
from app.parsing.ast_parser import parse_source_file
from app.retrieval.bm25_index import get_bm25_manager
from app.retrieval.qdrant_store import get_vector_store

logger = logging.getLogger(__name__)


def _update_repo(repo_id: str, **fields) -> None:
    db = get_db()
    fields["updated_at"] = utc_now()
    cols = ", ".join(f"{k} = ?" for k in fields.keys())
    vals = list(fields.values()) + [repo_id]
    db.execute(f"UPDATE repositories SET {cols} WHERE id = ?", tuple(vals))


def index_repository_sync(repo_id: str, session_id: str) -> None:
    """Synchronous full indexing pipeline suitable for FastAPI background tasks."""
    db = get_db()
    settings = get_settings()
    repo = db.fetch_one(
        "SELECT * FROM repositories WHERE id = ? AND session_id = ?", (repo_id, session_id)
    )
    if not repo:
        logger.warning("Repository %s not found for indexing.", repo_id)
        return

    local_path = Path(repo["local_path"])
    try:
        _update_repo(repo_id, status="indexing", progress=5, stage="Scanning source files", error_message="")

        files = collect_source_files(
            local_path,
            max_file_bytes=settings.max_file_size_kb * 1024,
            max_files=settings.max_files_per_repo,
        )
        if not files:
            raise ValueError("No supported source files were found in this repository.")

        total_files = len(files)
        languages: Dict[str, int] = {}
        total_lines = 0
        for f in files:
            lang = str(f["language"])
            languages[lang] = languages.get(lang, 0) + 1
            total_lines += int(f["line_count"])

        _update_repo(
            repo_id,
            progress=20,
            stage=f"AST parsing {total_files} files",
            total_files=total_files,
            total_lines=total_lines,
            languages_json=json.dumps(languages),
        )

        # Parse & chunk
        parsed_files = []
        file_rows = []
        symbol_rows = []
        chunk_rows = []
        chunks_for_qdrant = []
        total_functions = 0
        total_classes = 0
        seen_symbol_ids = set()
        seen_chunk_ids = set()

        for idx, f in enumerate(files):
            fpath = str(f["path"])
            lang = str(f["language"])
            content = str(f["content"])
            parsed = parse_source_file(fpath, lang, content)
            parsed_files.append(parsed)

            file_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"file:{repo_id}:{fpath}"))
            file_rows.append(
                (
                    file_id,
                    repo_id,
                    session_id,
                    fpath,
                    lang,
                    int(f["size_bytes"]),
                    int(f["line_count"]),
                    str(f["sha256"]),
                    json.dumps(parsed.imports),
                )
            )

            for sym in parsed.symbols:
                sid = str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        f"sym:{repo_id}:{sym.kind}:{sym.qualified_name}:{sym.start_line}:{sym.end_line}",
                    )
                )
                if sid in seen_symbol_ids:
                    continue
                seen_symbol_ids.add(sid)
                if sym.kind == "class":
                    total_classes += 1
                else:
                    total_functions += 1
                symbol_rows.append(
                    (
                        sid,
                        repo_id,
                        session_id,
                        fpath,
                        sym.name,
                        sym.qualified_name,
                        sym.kind,
                        sym.parent_name,
                        lang,
                        sym.start_line,
                        sym.end_line,
                        sym.signature,
                        sym.docstring,
                        json.dumps(sym.calls),
                        json.dumps(sym.inherits),
                    )
                )

            fchunks = chunk_parsed_file(repo_id, parsed, content)
            for ch in fchunks:
                if ch.chunk_id in seen_chunk_ids:
                    continue
                seen_chunk_ids.add(ch.chunk_id)
                chunk_rows.append(
                    (
                        ch.chunk_id,
                        repo_id,
                        session_id,
                        ch.file_path,
                        ch.language,
                        ch.symbol_name,
                        ch.class_name,
                        ch.chunk_type,
                        ch.start_line,
                        ch.end_line,
                        ch.content,
                        ch.enriched_text,
                        ch.token_estimate,
                    )
                )
                chunks_for_qdrant.append(
                    {
                        "chunk_id": ch.chunk_id,
                        "file_path": ch.file_path,
                        "language": ch.language,
                        "symbol_name": ch.symbol_name,
                        "class_name": ch.class_name,
                        "chunk_type": ch.chunk_type,
                        "start_line": ch.start_line,
                        "end_line": ch.end_line,
                        "enriched_text": ch.enriched_text,
                    }
                )

            if idx % 50 == 0 and total_files > 0:
                pct = 20 + int((idx / total_files) * 25)
                _update_repo(repo_id, progress=pct, stage=f"AST parsing ({idx + 1}/{total_files})")

        _update_repo(
            repo_id,
            progress=48,
            stage=f"Saving {len(chunk_rows)} code chunks to SQLite",
            total_chunks=len(chunk_rows),
            total_functions=total_functions,
            total_classes=total_classes,
        )

        # Replace metadata atomically in SQLite
        with db.connect() as conn:
            conn.execute("DELETE FROM files WHERE repo_id = ?", (repo_id,))
            conn.execute("DELETE FROM symbols WHERE repo_id = ?", (repo_id,))
            conn.execute("DELETE FROM chunks WHERE repo_id = ?", (repo_id,))
            conn.executemany(
                "INSERT INTO files (id, repo_id, session_id, path, language, size_bytes, line_count, sha256, imports_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                file_rows,
            )
            conn.executemany(
                "INSERT OR REPLACE INTO symbols (id, repo_id, session_id, file_path, name, qualified_name, kind, parent_name, language, start_line, end_line, signature, docstring, calls_json, inherits_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                symbol_rows,
            )
            conn.executemany(
                "INSERT OR REPLACE INTO chunks (id, repo_id, session_id, file_path, language, symbol_name, class_name, chunk_type, start_line, end_line, content, enriched_text, token_estimate) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                chunk_rows,
            )

        # Invalidate BM25 cache so next query picks up fresh chunks
        get_bm25_manager().invalidate(repo_id)

        # Build & store knowledge graph
        _update_repo(repo_id, progress=62, stage="Building knowledge graph relationships")
        g_nodes, g_edges = build_knowledge_graph(repo_id, session_id, parsed_files)
        graph_backend = get_graph_service().store_graph(repo_id, session_id, g_nodes, g_edges)

        # Generate embeddings & upsert to Qdrant
        _update_repo(
            repo_id,
            progress=76,
            stage=f"Generating embeddings for {len(chunks_for_qdrant)} chunks",
            graph_nodes=len(g_nodes),
            graph_edges=len(g_edges),
            graph_backend=graph_backend,
        )
        embedder = get_embedder()
        texts = [c["enriched_text"][:4000] for c in chunks_for_qdrant]
        vectors: List[List[float]] = []
        bs = settings.embedding_batch_size
        for i in range(0, len(texts), bs):
            batch_vecs = embedder.embed_texts(texts[i : i + bs])
            vectors.extend(batch_vecs)
            if len(texts) > 0:
                pct = 76 + int((min(i + bs, len(texts)) / len(texts)) * 18)
                _update_repo(repo_id, progress=pct, stage=f"Embedding & indexing ({min(i + bs, len(texts))}/{len(texts)})")

        _update_repo(repo_id, progress=95, stage="Storing vectors in Qdrant")
        get_vector_store().upsert_chunks(
            repo_id=repo_id,
            session_id=session_id,
            chunks=chunks_for_qdrant,
            vectors=vectors,
            dimension=embedder.dimension,
        )

        _update_repo(
            repo_id,
            status="completed",
            progress=100,
            stage="Indexed and ready",
            embedding_model=f"{embedder.provider_name}:{embedder.model_name}",
            graph_backend=graph_backend,
            indexed_at=utc_now(),
        )
        db.log_activity(
            session_id,
            "repo_indexed",
            f"Indexed '{repo['name']}' ({total_files} files, {len(chunk_rows)} chunks, {len(g_nodes)} nodes, {len(g_edges)} edges)",
            repo_id=repo_id,
        )
        logger.info("Indexed repository %s (%s): %d files, %d chunks, %d nodes", repo_id, repo["name"], total_files, len(chunk_rows), len(g_nodes))

    except Exception as exc:
        err = redact_secrets(str(exc))[:1000]
        logger.exception("Indexing failed for repository %s: %s", repo_id, err)
        _update_repo(repo_id, status="failed", stage="Indexing failed", error_message=err)
        db.log_activity(session_id, "repo_failed", f"Indexing failed for '{repo['name']}': {err}", repo_id=repo_id)


def create_repo_from_zip(
    session_id: str, zip_path: Path, display_name: str, description: str = ""
) -> str:
    """Create a repository entry and safely extract the uploaded ZIP."""
    settings = get_settings()
    repo_id = uuid.uuid4().hex[:16]
    dest_dir = settings.repos_dir / session_id / repo_id
    dest_dir.mkdir(parents=True, exist_ok=True)

    try:
        safe_extract_zip(
            zip_path=zip_path,
            dest_dir=dest_dir,
            max_extracted_bytes=settings.max_extracted_size_mb * 1024 * 1024,
            max_file_bytes=settings.max_file_size_kb * 1024,
            max_files=settings.max_files_per_repo,
        )
    except Exception:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise

    now = utc_now()
    db = get_db()
    db.execute(
        """
        INSERT INTO repositories
        (id, session_id, name, source_type, source_url, local_path, description, status, progress, stage, created_at, updated_at)
        VALUES (?, ?, ?, 'zip', '', ?, ?, 'queued', 0, 'Queued for indexing', ?, ?)
        """,
        (repo_id, session_id, display_name[:120], str(dest_dir), description[:500], now, now),
    )
    db.log_activity(session_id, "repo_uploaded", f"Uploaded ZIP repository '{display_name}'", repo_id=repo_id)
    return repo_id


async def create_repo_from_github(
    session_id: str, url: str, branch: Optional[str] = None, include_context: bool = True
) -> str:
    """Download a public GitHub repository archive and optional commits/issues/PR context."""
    settings = get_settings()
    owner, repo_name = parse_github_url(url)
    gh = GitHubClient()

    info = await gh.get_repo_info(owner, repo_name)
    chosen_branch = branch or info.get("default_branch") or "main"
    description = info.get("description") or ""

    repo_id = uuid.uuid4().hex[:16]
    dest_dir = settings.repos_dir / session_id / repo_id
    tmp_zip = settings.data_path / "tmp" / f"{repo_id}.zip"
    tmp_zip.parent.mkdir(parents=True, exist_ok=True)

    try:
        await gh.download_zipball(
            owner,
            repo_name,
            chosen_branch,
            tmp_zip,
            max_bytes=settings.max_upload_size_mb * 1024 * 1024,
        )
        safe_extract_zip(
            zip_path=tmp_zip,
            dest_dir=dest_dir,
            max_extracted_bytes=settings.max_extracted_size_mb * 1024 * 1024,
            max_file_bytes=settings.max_file_size_kb * 1024,
            max_files=settings.max_files_per_repo,
        )
    except Exception:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise
    finally:
        tmp_zip.unlink(missing_ok=True)

    gh_meta: Dict = {
        "owner": owner,
        "repo": repo_name,
        "stars": info.get("stargazers_count", 0),
        "forks": info.get("forks_count", 0),
        "open_issues": info.get("open_issues_count", 0),
        "primary_language": info.get("language") or "",
        "html_url": info.get("html_url") or url,
    }
    if include_context:
        ctx = await gh.fetch_context(owner, repo_name, limit=12)
        gh_meta.update(ctx)

    now = utc_now()
    db = get_db()
    db.execute(
        """
        INSERT INTO repositories
        (id, session_id, name, source_type, source_url, local_path, default_branch, description, status, progress, stage, github_meta_json, created_at, updated_at)
        VALUES (?, ?, ?, 'github', ?, ?, ?, ?, 'queued', 0, 'Queued for indexing', ?, ?, ?)
        """,
        (
            repo_id,
            session_id,
            f"{owner}/{repo_name}",
            info.get("html_url") or url,
            str(dest_dir),
            chosen_branch,
            description[:500],
            json.dumps(gh_meta),
            now,
            now,
        ),
    )
    db.log_activity(session_id, "repo_connected", f"Connected GitHub repository '{owner}/{repo_name}' ({chosen_branch})", repo_id=repo_id)
    return repo_id
