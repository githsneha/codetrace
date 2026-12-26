"""Unified GraphRAG service managing Neo4j primary store, SQLite fallback, and multi-hop expansion."""

from __future__ import annotations

import logging
from typing import Dict, List, Optional, Set, Tuple

from app.database.sqlite import get_db
from app.graphrag.neo4j_store import Neo4jGraphStore
from app.graphrag.sqlite_store import SQLiteGraphStore
from app.models.schemas import RetrievedChunk

logger = logging.getLogger(__name__)


class GraphService:
    def __init__(self) -> None:
        self.neo4j = Neo4jGraphStore()
        self.sqlite = SQLiteGraphStore()

    def active_backend(self) -> str:
        if self.neo4j.connect():
            return "neo4j"
        return "sqlite_fallback"

    def store_graph(self, repo_id: str, session_id: str, nodes: List[Dict], edges: List[Dict]) -> str:
        """Always mirror graph in SQLite for fast impact/fallback; write to Neo4j when available."""
        self.sqlite.replace_repo_graph(repo_id, session_id, nodes, edges)
        if self.neo4j.connect():
            try:
                self.neo4j.replace_repo_graph(repo_id, session_id, nodes, edges)
                return "neo4j"
            except Exception as exc:
                logger.warning("Failed writing graph to Neo4j (%s); using SQLite graph store.", exc)
        return "sqlite_fallback"

    def delete_repo_graph(self, repo_id: str) -> None:
        self.sqlite.delete_repo_graph(repo_id)
        try:
            self.neo4j.delete_repo_graph(repo_id)
        except Exception:
            pass

    def get_graph(
        self,
        repo_id: str,
        session_id: str,
        rel_types: Optional[List[str]] = None,
        node_types: Optional[List[str]] = None,
        search: Optional[str] = None,
        limit: int = 250,
    ) -> Tuple[List[Dict], List[Dict], int, int, str]:
        if self.neo4j.connect():
            try:
                nodes, edges, tn, te = self.neo4j.get_graph(
                    repo_id, session_id, rel_types, node_types, search, limit
                )
                return nodes, edges, tn, te, "neo4j"
            except Exception as exc:
                logger.debug("Neo4j get_graph fallback: %s", exc)
        nodes, edges, tn, te = self.sqlite.get_graph(
            repo_id, session_id, rel_types, node_types, search, limit
        )
        return nodes, edges, tn, te, "sqlite_fallback"

    def find_nodes_by_chunks(
        self, repo_id: str, session_id: str, chunks: List[RetrievedChunk]
    ) -> List[str]:
        if not chunks:
            return []
        db = get_db()
        file_paths = sorted({c.file_path for c in chunks})
        sym_names = sorted({c.symbol_name for c in chunks if c.symbol_name})
        seed_ids: Set[str] = set()

        if sym_names:
            ph = ",".join("?" for _ in sym_names)
            rows = db.fetch_all(
                f"SELECT id FROM graph_nodes WHERE repo_id = ? AND session_id = ? AND name IN ({ph}) LIMIT 20",
                (repo_id, session_id, *sym_names),
            )
            seed_ids.update(r["id"] for r in rows)

        if file_paths:
            ph = ",".join("?" for _ in file_paths)
            rows = db.fetch_all(
                f"SELECT id FROM graph_nodes WHERE repo_id = ? AND session_id = ? AND node_type = 'File' AND file_path IN ({ph}) LIMIT 20",
                (repo_id, session_id, *file_paths),
            )
            seed_ids.update(r["id"] for r in rows)

        return list(seed_ids)[:16]

    def get_neighbors(
        self, repo_id: str, session_id: str, seed_ids: List[str], depth: int = 2, limit: int = 60
    ) -> Tuple[List[Dict], List[Dict], str]:
        if self.neo4j.connect():
            try:
                n, e = self.neo4j.get_neighbors(repo_id, session_id, seed_ids, depth=depth, limit=limit)
                if n:
                    return n, e, "neo4j"
            except Exception:
                pass
        n, e = self.sqlite.get_neighbors(repo_id, session_id, seed_ids, depth=depth, limit=limit)
        return n, e, "sqlite_fallback"

    def expand_context(
        self,
        repo_id: str,
        session_id: str,
        chunks: List[RetrievedChunk],
        max_extra_chunks: int = 4,
    ) -> Tuple[List[str], List[Dict], List[RetrievedChunk]]:
        """Perform multi-hop GraphRAG expansion around retrieved chunks.

        Returns (readable_graph_paths, graph_edges_summary, extra_chunks).
        """
        seed_ids = self.find_nodes_by_chunks(repo_id, session_id, chunks)
        if not seed_ids:
            return [], [], []

        nodes, edges, _ = self.get_neighbors(repo_id, session_id, seed_ids, depth=2, limit=50)
        node_map = {n["id"]: n for n in nodes}

        paths: List[str] = []
        edge_summaries: List[Dict] = []
        existing_files = {c.file_path for c in chunks}
        existing_ids = {c.chunk_id for c in chunks}
        related_files: List[str] = []

        for e in edges:
            src = node_map.get(e["source"])
            tgt = node_map.get(e["target"])
            if not src or not tgt:
                continue
            rt = e["rel_type"]
            if rt in {"CALLS", "DEPENDS_ON", "IMPORTS", "INHERITS"}:
                s_lbl = f"{src['name']}" + (f" ({src['file_path']})" if src["file_path"] and src["node_type"] != "File" else "")
                t_lbl = f"{tgt['name']}" + (f" ({tgt['file_path']})" if tgt["file_path"] and tgt["node_type"] != "File" else "")
                path_str = f"{s_lbl} --[{rt}]--> {t_lbl}"
                if path_str not in paths:
                    paths.append(path_str)
                    edge_summaries.append(
                        {
                            "source": src["name"],
                            "source_file": src["file_path"],
                            "relation": rt,
                            "target": tgt["name"],
                            "target_file": tgt["file_path"],
                        }
                    )
                for cand in (src, tgt):
                    fp = cand.get("file_path") or ""
                    if fp and fp not in existing_files and cand["node_type"] in {"File", "Class", "Function", "Method"}:
                        if fp not in related_files:
                            related_files.append(fp)

        extra_chunks: List[RetrievedChunk] = []
        if related_files and max_extra_chunks > 0:
            db = get_db()
            ph = ",".join("?" for _ in related_files[:6])
            rows = db.fetch_all(
                f"SELECT id, file_path, language, symbol_name, class_name, chunk_type, start_line, end_line, content "
                f"FROM chunks WHERE repo_id = ? AND session_id = ? AND file_path IN ({ph}) LIMIT ?",
                (repo_id, session_id, *related_files[:6], max_extra_chunks * 2),
            )
            for r in rows:
                if r["id"] in existing_ids:
                    continue
                extra_chunks.append(
                    RetrievedChunk(
                        chunk_id=r["id"],
                        file_path=r["file_path"],
                        language=r["language"],
                        symbol_name=r["symbol_name"] or "",
                        class_name=r["class_name"] or "",
                        chunk_type=r["chunk_type"],
                        start_line=int(r["start_line"]),
                        end_line=int(r["end_line"]),
                        content=r["content"],
                        final_score=0.25,
                        source="graph",
                    )
                )
                if len(extra_chunks) >= max_extra_chunks:
                    break

        return paths[:25], edge_summaries[:25], extra_chunks

    def analyze_impact(
        self,
        repo_id: str,
        session_id: str,
        node_id: Optional[str] = None,
        symbol_name: Optional[str] = None,
        max_depth: int = 4,
    ) -> Optional[Dict]:
        db = get_db()
        target_id = node_id
        if not target_id and symbol_name:
            row = db.fetch_one(
                "SELECT id FROM graph_nodes WHERE repo_id = ? AND session_id = ? AND LOWER(name) = LOWER(?) "
                "ORDER BY CASE node_type WHEN 'Function' THEN 1 WHEN 'Method' THEN 2 WHEN 'Class' THEN 3 ELSE 4 END LIMIT 1",
                (repo_id, session_id, symbol_name.strip()),
            )
            if not row:
                row = db.fetch_one(
                    "SELECT id FROM graph_nodes WHERE repo_id = ? AND session_id = ? AND LOWER(name) LIKE ? LIMIT 1",
                    (repo_id, session_id, f"%{symbol_name.strip().lower()}%"),
                )
            if row:
                target_id = row["id"]
        if not target_id:
            return None

        res = self.sqlite.traverse_incoming_and_outgoing(repo_id, session_id, target_id, max_depth=max_depth)
        if not res:
            return None
        res["backend"] = self.active_backend()
        return res


_graph_service: Optional[GraphService] = None


def get_graph_service() -> GraphService:
    global _graph_service
    if _graph_service is None:
        _graph_service = GraphService()
    return _graph_service
