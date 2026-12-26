# CodeTrace API Reference

Base prefix: `/api/v1` (Interactive OpenAPI docs available at `http://localhost:8000/docs`).

All repository-scoped endpoints support session isolation via the optional `X-Session-Id` request header (4–64 alphanumeric, `-`, or `_` chars).

## System
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Live status of Qdrant, Neo4j/SQLite graph backend, LLM, embeddings, GitHub token |
| `GET` | `/dashboard` | Aggregated KPIs, language breakdown, recent investigations & activity |
| `GET` | `/settings` | Non-secret active configuration and available Tree-sitter parsers |
| `PATCH` | `/settings` | Update runtime retrieval settings (Top-K, reranking, model name) |

## Repositories & Ingestion
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/repositories` | List repositories in current session |
| `POST` | `/repositories/upload` | Upload `.zip` archive (multipart) and start indexing |
| `POST` | `/repositories/github` | Connect public GitHub URL, fetch archive + commits/issues/PRs, and index |
| `GET` | `/repositories/{repo_id}` | Get repository metadata and live indexing progress |
| `POST` | `/repositories/{repo_id}/reindex` | Trigger full re-indexing pipeline |
| `DELETE` | `/repositories/{repo_id}` | Delete repo files, SQLite metadata, Qdrant collection, and graph |
| `GET` | `/repositories/{repo_id}/files` | List indexed files (`?q=`, `?language=`) |
| `GET` | `/repositories/{repo_id}/file?path=...` | Retrieve file content and parsed AST symbols |
| `GET` | `/repositories/{repo_id}/symbols` | Search extracted classes, functions, and methods |

## Retrieval & AI Investigation
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/repositories/{repo_id}/search` | Run `hybrid`, `vector`, or `bm25` retrieval with optional reranking & graph expansion |
| `POST` | `/assistant/query` | Ask a natural-language question and receive structured, cited JSON + markdown |
| `POST` | `/assistant/stream` | SSE stream emitting routing status and final structured answer |
| `GET` | `/assistant/conversations` | List saved chat conversations |
| `GET` | `/assistant/conversations/{id}/messages` | Retrieve messages and evidence for a conversation |
| `DELETE` | `/assistant/conversations/{id}` | Delete a conversation |
| `POST` | `/bug-investigation` | Parse error/stack trace, match code & graph, return hypotheses & debugging steps |

## Knowledge Graph & Impact Analysis
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/repositories/{repo_id}/graph` | Query nodes & edges (`?rel_types=`, `?node_types=`, `?search=`, `?limit=`) |
| `GET` | `/repositories/{repo_id}/graph/neighbors/{node_id}` | Multi-hop neighbor traversal (`?depth=1..4`) |
| `POST` | `/repositories/{repo_id}/impact` | Compute direct callers, indirect dependents, affected files, risk score & subgraph |

## Evaluation
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/evaluation/run` | Compute Precision@K, Recall@K, MRR, context relevance, and reranking comparison |
| `GET` | `/evaluation/runs/{repo_id}` | List historical evaluation runs for a repository |
