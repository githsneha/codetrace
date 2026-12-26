# CodeTrace — Architecture Overview

## High-Level Data Flow

```text
Repository (ZIP / Public GitHub)
   │
   ▼
Safe Extraction & Filtering
   - Zip-slip & zip-bomb guard, symlink rejection
   - Excludes node_modules, .git, venv, dist, build, binaries, .env, *.key/*.pem
   │
   ▼
AST Parsing (Tree-sitter + Python AST)
   - Languages: Python (AST + Tree-sitter), JavaScript, TypeScript, TSX, Java, C/C++, Go, Rust
   - Regex structural fallback for secondary languages (SQL, Ruby, PHP, etc.)
   - Extracts files, modules, classes, functions, methods, imports, calls, inheritance
   │
   ▼
Semantic Code Chunking
   - Function, method, and class-header chunks preserving exact file paths & line ranges
   - Module-window chunks for uncovered top-level code/config/docs
   - Enriched header text (File, Language, Type, Class, Symbol, Imports, Docstring)
   │
   ├──► SQLite Metadata Store (repositories, files, symbols, chunks, chats, eval runs)
   ├──► Qdrant Vector Store (embedded local disk OR remote Qdrant server)
   ├──► BM25 Keyword Index (code-aware camelCase/snake_case tokenizer)
   └──► Knowledge Graph Store (Neo4j Cypher primary + SQLite BFS/DFS fallback)
          Node types: File, Module, Class, Function, Method, Import
          Edge types: CONTAINS, IMPORTS, CALLS, INHERITS, DEPENDS_ON
```

## Retrieval & Investigation Pipeline

1. **Query Routing** (`app/agents/orchestrator.py`): Detects dependency/flow/impact queries (`graph+hybrid`) vs implementation/debugging queries (`hybrid`).
2. **Hybrid Retrieval** (`app/retrieval/hybrid.py`):
   - Qdrant cosine similarity vector search (filtered by `repo_id` and `session_id`)
   - BM25Okapi keyword scoring over code-tokenized identifiers
   - Reciprocal Rank Fusion (RRF): `score = sum(1 / (rrf_k + rank))`
3. **Reranking** (`app/retrieval/reranker.py`):
   - Uses HuggingFace `CrossEncoder` when `sentence-transformers` is installed
   - Otherwise uses a deterministic code-aware structural reranker boosting exact symbol/file matches, identifier coverage, and chunk focus
4. **GraphRAG Multi-Hop Expansion** (`app/graphrag/service.py`):
   - Maps retrieved chunks to graph nodes
   - Traverses 2-hop neighborhoods for `CALLS`, `DEPENDS_ON`, `IMPORTS`, and `INHERITS` edges
   - Pulls cross-file contextual snippets from linked symbols
5. **Security Boundary & Grounded Synthesis**:
   - Secrets redacted before prompts and logs
   - Untrusted code wrapped in `<untrusted_repo_code>` delimiters with injection-tag neutralization
   - LLM (`Gemini` or OpenAI-compatible) returns structured JSON verified against retrieved file paths
   - If no LLM key is configured, returns full retrieved code & graph evidence with setup instructions — zero fabricated text

## Evaluation Pipeline

- Computes real **Precision@K**, **Recall@K**, **MRR**, and **lexical Context Relevance** directly against symbol-grounded queries extracted from the indexed repository.
- Supports side-by-side **with vs without reranking** comparisons persisted in SQLite.
- Includes optional RAGAS hook for LLM-as-judge faithfulness/answer relevance when `ragas` and an LLM key are present.
