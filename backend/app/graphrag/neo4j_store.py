"""Neo4j Cypher-backed knowledge graph store."""

from __future__ import annotations

import json
import logging
import time
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings

logger = logging.getLogger(__name__)

VALID_REL_TYPES = {"CONTAINS", "IMPORTS", "CALLS", "INHERITS", "DEPENDS_ON"}
VALID_NODE_TYPES = {"File", "Module", "Class", "Function", "Method", "Import"}


class Neo4jGraphStore:
    """Real Neo4j implementation using parameterized Cypher queries."""

    def __init__(self) -> None:
        settings = get_settings()
        self.uri = settings.neo4j_uri
        self.user = settings.neo4j_user
        self.password = settings.neo4j_password
        self.database = settings.neo4j_database
        self._driver = None
        self._connected = False
        self._last_failed_at: float = 0.0

    def connect(self) -> bool:
        if not get_settings().neo4j_enabled:
            return False
        if self._driver is not None and self._connected:
            return True
        if self._last_failed_at and (time.monotonic() - self._last_failed_at) < 30.0:
            return False
        driver = None
        try:
            from neo4j import GraphDatabase  # type: ignore

            driver = GraphDatabase.driver(
                self.uri,
                auth=(self.user, self.password),
                connection_timeout=1.5,
            )
            driver.verify_connectivity()
            self._driver = driver
            self._connected = True
            self._last_failed_at = 0.0
            logger.info("Connected to Neo4j at %s", self.uri)
            return True
        except Exception as exc:
            if driver is not None:
                try:
                    driver.close()
                except Exception:
                    pass
            logger.info("Neo4j unavailable at %s (%s); will use SQLite graph fallback.", self.uri, exc)
            self._connected = False
            self._driver = None
            self._last_failed_at = time.monotonic()
            return False

    def close(self) -> None:
        if self._driver is not None:
            try:
                self._driver.close()
            except Exception:
                pass
            self._driver = None
            self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected and self._driver is not None

    def replace_repo_graph(
        self, repo_id: str, session_id: str, nodes: List[Dict], edges: List[Dict]
    ) -> None:
        if not self.connect():
            raise RuntimeError("Neo4j is not connected")
        with self._driver.session(database=self.database) as sess:
            sess.run(
                "MATCH (n:CodeEntity {repo_id: $repo_id}) DETACH DELETE n",
                repo_id=repo_id,
            )
            # Batch-insert nodes
            for i in range(0, len(nodes), 250):
                batch = [
                    {
                        "id": n["id"],
                        "repo_id": repo_id,
                        "session_id": session_id,
                        "node_type": n["node_type"] if n["node_type"] in VALID_NODE_TYPES else "Module",
                        "name": n["name"],
                        "qualified_name": n["qualified_name"],
                        "file_path": n.get("file_path", ""),
                        "language": n.get("language", ""),
                        "start_line": int(n.get("start_line", 0)),
                        "end_line": int(n.get("end_line", 0)),
                        "properties_json": json.dumps(n.get("properties", {})),
                    }
                    for n in nodes[i : i + 250]
                ]
                sess.run(
                    """
                    UNWIND $batch AS row
                    CREATE (n:CodeEntity {
                        id: row.id,
                        repo_id: row.repo_id,
                        session_id: row.session_id,
                        node_type: row.node_type,
                        name: row.name,
                        qualified_name: row.qualified_name,
                        file_path: row.file_path,
                        language: row.language,
                        start_line: row.start_line,
                        end_line: row.end_line,
                        properties_json: row.properties_json
                    })
                    """,
                    batch=batch,
                )

            # Group edges by validated relationship type for safe Cypher labels
            by_rel: Dict[str, List[Dict]] = {}
            for e in edges:
                rt = e["rel_type"] if e["rel_type"] in VALID_REL_TYPES else "DEPENDS_ON"
                by_rel.setdefault(rt, []).append(
                    {
                        "id": e["id"],
                        "source_id": e["source_id"],
                        "target_id": e["target_id"],
                        "weight": float(e.get("weight", 1.0)),
                    }
                )
            for rel_type, rel_edges in by_rel.items():
                for i in range(0, len(rel_edges), 250):
                    batch = rel_edges[i : i + 250]
                    sess.run(
                        f"""
                        UNWIND $batch AS row
                        MATCH (a:CodeEntity {{id: row.source_id, repo_id: $repo_id}})
                        MATCH (b:CodeEntity {{id: row.target_id, repo_id: $repo_id}})
                        MERGE (a)-[r:{rel_type} {{id: row.id}}]->(b)
                        SET r.weight = row.weight, r.repo_id = $repo_id, r.session_id = $session_id
                        """,
                        batch=batch,
                        repo_id=repo_id,
                        session_id=session_id,
                    )

    def delete_repo_graph(self, repo_id: str) -> None:
        if not self.connect():
            return
        with self._driver.session(database=self.database) as sess:
            sess.run("MATCH (n:CodeEntity {repo_id: $repo_id}) DETACH DELETE n", repo_id=repo_id)

    @staticmethod
    def _to_node_dict(record) -> Dict:
        props = {}
        try:
            props = json.loads(record.get("properties_json") or "{}")
        except Exception:
            pass
        return {
            "id": record["id"],
            "node_type": record["node_type"],
            "name": record["name"],
            "qualified_name": record["qualified_name"],
            "file_path": record.get("file_path", ""),
            "language": record.get("language", ""),
            "start_line": int(record.get("start_line", 0) or 0),
            "end_line": int(record.get("end_line", 0) or 0),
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
        if not self.connect():
            raise RuntimeError("Neo4j not connected")
        safe_rels = [r for r in (rel_types or []) if r in VALID_REL_TYPES]
        safe_ntypes = [t for t in (node_types or []) if t in VALID_NODE_TYPES]

        with self._driver.session(database=self.database) as sess:
            counts = sess.run(
                "MATCH (n:CodeEntity {repo_id: $repo_id, session_id: $sid}) "
                "OPTIONAL MATCH (n)-[r]->(:CodeEntity {repo_id: $repo_id}) "
                "RETURN count(DISTINCT n) AS tn, count(DISTINCT r) AS te",
                repo_id=repo_id,
                sid=session_id,
            ).single()
            total_nodes = int(counts["tn"]) if counts else 0
            total_edges = int(counts["te"]) if counts else 0

            where = ["n.repo_id = $repo_id", "n.session_id = $sid"]
            params: Dict = {"repo_id": repo_id, "sid": session_id, "limit": limit}
            if safe_ntypes:
                where.append("n.node_type IN $ntypes")
                params["ntypes"] = safe_ntypes
            if search:
                where.append("(toLower(n.name) CONTAINS toLower($q) OR toLower(n.file_path) CONTAINS toLower($q))")
                params["q"] = search

            node_rows = sess.run(
                f"MATCH (n:CodeEntity) WHERE {' AND '.join(where)} RETURN n LIMIT $limit",
                **params,
            )
            nodes = [self._to_node_dict(r["n"]) for r in node_rows]
            node_ids = [n["id"] for n in nodes]
            if not node_ids:
                return [], [], total_nodes, total_edges

            rel_filter = f"AND type(r) IN $rels" if safe_rels else ""
            edge_rows = sess.run(
                f"""
                MATCH (a:CodeEntity)-[r]->(b:CodeEntity)
                WHERE a.repo_id = $repo_id AND a.id IN $ids AND b.id IN $ids {rel_filter}
                RETURN r.id AS id, a.id AS source, b.id AS target, type(r) AS rel_type, coalesce(r.weight, 1.0) AS weight
                LIMIT 800
                """,
                repo_id=repo_id,
                ids=node_ids,
                rels=safe_rels,
            )
            edges = [
                {
                    "id": er["id"] or f"{er['source']}-{er['rel_type']}-{er['target']}",
                    "source": er["source"],
                    "target": er["target"],
                    "rel_type": er["rel_type"],
                    "weight": float(er["weight"]),
                }
                for er in edge_rows
            ]
            return nodes, edges, total_nodes, total_edges

    def get_neighbors(
        self, repo_id: str, session_id: str, seed_ids: List[str], depth: int = 2, limit: int = 80
    ) -> Tuple[List[Dict], List[Dict]]:
        if not self.connect() or not seed_ids:
            return [], []
        safe_depth = max(1, min(depth, 4))
        with self._driver.session(database=self.database) as sess:
            rows = sess.run(
                f"""
                MATCH (s:CodeEntity {{repo_id: $repo_id, session_id: $sid}})
                WHERE s.id IN $seeds
                MATCH p = (s)-[*1..{safe_depth}]-(t:CodeEntity {{repo_id: $repo_id}})
                WITH collect(DISTINCT s) + collect(DISTINCT t) AS ns,
                     reduce(acc = [], rels IN collect(relationships(p)) | acc + rels) AS rs
                RETURN ns[0..$limit] AS nodes, rs[0..300] AS rels
                """,
                repo_id=repo_id,
                sid=session_id,
                seeds=seed_ids,
                limit=limit,
            ).single()
            if not rows:
                return [], []
            nodes = [self._to_node_dict(n) for n in (rows["nodes"] or [])]
            node_id_set = {n["id"] for n in nodes}
            edges = []
            seen_e = set()
            for r in rows["rels"] or []:
                src = r.start_node["id"]
                tgt = r.end_node["id"]
                rt = r.type
                eid = r.get("id") or f"{src}:{rt}:{tgt}"
                if src in node_id_set and tgt in node_id_set and eid not in seen_e:
                    seen_e.add(eid)
                    edges.append(
                        {"id": eid, "source": src, "target": tgt, "rel_type": rt, "weight": float(r.get("weight", 1.0))}
                    )
            return nodes, edges
