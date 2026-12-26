"""SQLite-backed knowledge graph fallback implementing real multi-hop BFS traversals."""

from __future__ import annotations

import json
from collections import deque
from typing import Dict, List, Optional, Set, Tuple

from app.database.sqlite import get_db


class SQLiteGraphStore:
    """Persists and queries the exact same typed CodeEntity graph in SQLite when Neo4j is offline."""

    def replace_repo_graph(
        self, repo_id: str, session_id: str, nodes: List[Dict], edges: List[Dict]
    ) -> None:
        db = get_db()
        with db.connect() as conn:
            conn.execute("DELETE FROM graph_edges WHERE repo_id = ?", (repo_id,))
            conn.execute("DELETE FROM graph_nodes WHERE repo_id = ?", (repo_id,))
            conn.executemany(
                """
                INSERT INTO graph_nodes
                (id, repo_id, session_id, node_type, name, qualified_name, file_path, language, start_line, end_line, properties_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        n["id"],
                        repo_id,
                        session_id,
                        n["node_type"],
                        n["name"],
                        n["qualified_name"],
                        n.get("file_path", ""),
                        n.get("language", ""),
                        int(n.get("start_line", 0)),
                        int(n.get("end_line", 0)),
                        json.dumps(n.get("properties", {})),
                    )
                    for n in nodes
                ],
            )
            conn.executemany(
                """
                INSERT INTO graph_edges
                (id, repo_id, session_id, source_id, target_id, rel_type, weight, properties_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        e["id"],
                        repo_id,
                        session_id,
                        e["source_id"],
                        e["target_id"],
                        e["rel_type"],
                        float(e.get("weight", 1.0)),
                        json.dumps(e.get("properties", {})),
                    )
                    for e in edges
                ],
            )

    def delete_repo_graph(self, repo_id: str) -> None:
        db = get_db()
        db.execute("DELETE FROM graph_edges WHERE repo_id = ?", (repo_id,))
        db.execute("DELETE FROM graph_nodes WHERE repo_id = ?", (repo_id,))

    @staticmethod
    def _row_to_node(r: Dict) -> Dict:
        try:
            props = json.loads(r.get("properties_json") or "{}")
        except Exception:
            props = {}
        return {
            "id": r["id"],
            "node_type": r["node_type"],
            "name": r["name"],
            "qualified_name": r["qualified_name"],
            "file_path": r.get("file_path", ""),
            "language": r.get("language", ""),
            "start_line": int(r.get("start_line", 0) or 0),
            "end_line": int(r.get("end_line", 0) or 0),
            "properties": props,
        }

    def get_graph(
        self,
        repo_id: str,
        session_id: str,
        rel_types: Optional[List[str]] = None,
        node_types: Optional[List[str]] = None,
        search: Optional[str] = None,
        limit: int = 250,
    ) -> Tuple[List[Dict], List[Dict], int, int]:
        db = get_db()
        tn_row = db.fetch_one(
            "SELECT COUNT(*) AS c FROM graph_nodes WHERE repo_id = ? AND session_id = ?",
            (repo_id, session_id),
        )
        te_row = db.fetch_one(
            "SELECT COUNT(*) AS c FROM graph_edges WHERE repo_id = ? AND session_id = ?",
            (repo_id, session_id),
        )
        total_nodes = int(tn_row["c"]) if tn_row else 0
        total_edges = int(te_row["c"]) if te_row else 0

        clauses = ["repo_id = ?", "session_id = ?"]
        params: List = [repo_id, session_id]
        if node_types:
            placeholders = ",".join("?" for _ in node_types)
            clauses.append(f"node_type IN ({placeholders})")
            params.extend(node_types)
        if search:
            clauses.append("(LOWER(name) LIKE ? OR LOWER(file_path) LIKE ?)")
            like = f"%{search.lower()}%"
            params.extend([like, like])

        params.append(limit)
        rows = db.fetch_all(
            f"SELECT * FROM graph_nodes WHERE {' AND '.join(clauses)} "
            f"ORDER BY CASE node_type WHEN 'File' THEN 1 WHEN 'Class' THEN 2 WHEN 'Function' THEN 3 WHEN 'Method' THEN 4 WHEN 'Module' THEN 5 ELSE 6 END, name "
            f"LIMIT ?",
            tuple(params),
        )
        nodes = [self._row_to_node(r) for r in rows]
        if not nodes:
            return [], [], total_nodes, total_edges

        node_ids = [n["id"] for n in nodes]
        id_placeholders = ",".join("?" for _ in node_ids)
        e_clauses = [
            "repo_id = ?",
            f"source_id IN ({id_placeholders})",
            f"target_id IN ({id_placeholders})",
        ]
        e_params: List = [repo_id, *node_ids, *node_ids]
        if rel_types:
            r_ph = ",".join("?" for _ in rel_types)
            e_clauses.append(f"rel_type IN ({r_ph})")
            e_params.extend(rel_types)

        erows = db.fetch_all(
            f"SELECT id, source_id, target_id, rel_type, weight FROM graph_edges WHERE {' AND '.join(e_clauses)} LIMIT 800",
            tuple(e_params),
        )
        edges = [
            {
                "id": er["id"],
                "source": er["source_id"],
                "target": er["target_id"],
                "rel_type": er["rel_type"],
                "weight": float(er["weight"]),
            }
            for er in erows
        ]
        return nodes, edges, total_nodes, total_edges

    def get_neighbors(
        self, repo_id: str, session_id: str, seed_ids: List[str], depth: int = 2, limit: int = 80
    ) -> Tuple[List[Dict], List[Dict]]:
        if not seed_ids:
            return [], []
        db = get_db()
        all_nodes = db.fetch_all(
            "SELECT * FROM graph_nodes WHERE repo_id = ? AND session_id = ?",
            (repo_id, session_id),
        )
        all_edges = db.fetch_all(
            "SELECT id, source_id, target_id, rel_type, weight FROM graph_edges WHERE repo_id = ? AND session_id = ?",
            (repo_id, session_id),
        )
        node_map = {r["id"]: self._row_to_node(r) for r in all_nodes}
        adj: Dict[str, List[Dict]] = {}
        for e in all_edges:
            adj.setdefault(e["source_id"], []).append(e)
            adj.setdefault(e["target_id"], []).append(e)

        visited: Set[str] = set()
        queue: deque[Tuple[str, int]] = deque()
        for sid in seed_ids:
            if sid in node_map and sid not in visited:
                visited.add(sid)
                queue.append((sid, 0))

        while queue and len(visited) < limit:
            cur, d = queue.popleft()
            if d >= depth:
                continue
            for e in adj.get(cur, []):
                nxt = e["target_id"] if e["source_id"] == cur else e["source_id"]
                if nxt in node_map and nxt not in visited:
                    visited.add(nxt)
                    queue.append((nxt, d + 1))
                    if len(visited) >= limit:
                        break

        nodes = [node_map[nid] for nid in visited]
        edges = [
            {
                "id": e["id"],
                "source": e["source_id"],
                "target": e["target_id"],
                "rel_type": e["rel_type"],
                "weight": float(e["weight"]),
            }
            for e in all_edges
            if e["source_id"] in visited and e["target_id"] in visited
        ]
        return nodes, edges

    def traverse_incoming_and_outgoing(
        self, repo_id: str, session_id: str, target_id: str, max_depth: int = 4
    ) -> Dict:
        """Compute direct callers, indirect dependents, imports, and related classes."""
        db = get_db()
        all_nodes = db.fetch_all(
            "SELECT * FROM graph_nodes WHERE repo_id = ? AND session_id = ?",
            (repo_id, session_id),
        )
        all_edges = db.fetch_all(
            "SELECT id, source_id, target_id, rel_type, weight FROM graph_edges WHERE repo_id = ? AND session_id = ?",
            (repo_id, session_id),
        )
        node_map = {r["id"]: self._row_to_node(r) for r in all_nodes}
        if target_id not in node_map:
            return {}

        incoming: Dict[str, List[Dict]] = {}
        outgoing: Dict[str, List[Dict]] = {}
        for e in all_edges:
            outgoing.setdefault(e["source_id"], []).append(e)
            incoming.setdefault(e["target_id"], []).append(e)

        direct_callers: Set[str] = set()
        for e in incoming.get(target_id, []):
            if e["rel_type"] in {"CALLS", "DEPENDS_ON", "IMPORTS", "INHERITS"}:
                direct_callers.add(e["source_id"])

        # BFS upward through incoming dependency/call/import/inherits edges
        visited_up: Set[str] = {target_id}
        q: deque[Tuple[str, int]] = deque([(target_id, 0)])
        indirect_dependents: Set[str] = set()
        while q:
            cur, d = q.popleft()
            if d >= max_depth:
                continue
            for e in incoming.get(cur, []):
                if e["rel_type"] in {"CALLS", "DEPENDS_ON", "IMPORTS", "INHERITS"}:
                    src = e["source_id"]
                    if src in node_map and src not in visited_up:
                        visited_up.add(src)
                        if d >= 1:
                            indirect_dependents.add(src)
                        q.append((src, d + 1))

        # Outgoing imports & dependencies
        imported_modules: Set[str] = set()
        related_classes: Set[str] = set()
        for e in outgoing.get(target_id, []):
            tgt = e["target_id"]
            if tgt not in node_map:
                continue
            if e["rel_type"] in {"IMPORTS", "DEPENDS_ON"}:
                imported_modules.add(tgt)
            if node_map[tgt]["node_type"] == "Class":
                related_classes.add(tgt)
        for nid in direct_callers | indirect_dependents:
            if node_map[nid]["node_type"] == "Class":
                related_classes.add(nid)

        sub_ids = {target_id} | direct_callers | indirect_dependents | imported_modules | related_classes
        sub_nodes = [node_map[nid] for nid in list(sub_ids)[:120]]
        sub_id_set = {n["id"] for n in sub_nodes}
        sub_edges = [
            {
                "id": e["id"],
                "source": e["source_id"],
                "target": e["target_id"],
                "rel_type": e["rel_type"],
                "weight": float(e["weight"]),
            }
            for e in all_edges
            if e["source_id"] in sub_id_set and e["target_id"] in sub_id_set
        ]

        return {
            "target_node": node_map[target_id],
            "direct_callers": [node_map[i] for i in direct_callers if i in node_map],
            "indirect_dependents": [node_map[i] for i in indirect_dependents if i in node_map],
            "imported_modules": [node_map[i] for i in imported_modules if i in node_map],
            "related_classes": [node_map[i] for i in related_classes if i in node_map],
            "sub_nodes": sub_nodes,
            "sub_edges": sub_edges,
        }
