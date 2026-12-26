# CodeTrace — AI-Powered Software Engineering Investigation Assistant

CodeTrace helps developers understand, investigate, and debug unfamiliar codebases using **AST-based code parsing (Tree-sitter + Python AST)**, **Hybrid RAG (Qdrant + BM25 + RRF + Reranking)**, and **GraphRAG (Neo4j knowledge graph + SQLite fallback)**.

## Features

- **Repository Ingestion**: Safe ZIP archive upload (zip-slip/zip-bomb protected) and public GitHub repository URL ingestion with optional commits, pull requests, and issues context.
- **AST-Based Parsing & Semantic Chunking**: Tree-sitter grammars for Python, JavaScript, TypeScript, TSX, Java, C/C++, Go, and Rust, enriched with Python's `ast` module. Preserves file paths, symbols, and line numbers while skipping `node_modules`, `.git`, `venv`, binaries, and `.env` secrets.
- **Hybrid Code RAG Pipeline**: Qdrant vector search (embedded disk mode locally or server mode via Docker) fused with code-aware BM25 (`rank-bm25`) using Reciprocal Rank Fusion (RRF) and reranking (Cross-Encoder when installed, else deterministic structural reranker).
- **GraphRAG Knowledge Graph**: Extracts `File`, `Module`, `Class`, `Function`, `Method`, and `Import` entities connected by `CONTAINS`, `IMPORTS`, `CALLS`, `INHERITS`, and `DEPENDS_ON` relationships. Powered by **Neo4j Cypher** when running, with a real multi-hop **SQLite graph fallback** for zero-dependency local runs.
- **AI Code Investigation Assistant**: Adaptive query routing, prompt-injection-hardened code boundaries, structured responses (Summary, Relevant Files, Investigation, Possible Causes, Debugging Steps, Source References), expandable evidence panels, and persistent conversation history.
- **Bug Investigation Mode**: Parses Python/JS/Java stack traces, pulls matching source code and graph traces, incorporates GitHub context, and presents evidence-backed hypotheses (never claiming unverified causes as confirmed bugs).
- **Impact Analysis**: Multi-hop graph traversal computing direct callers, indirect dependents, imported modules, related classes, affected files, risk score, and an interactive subgraph.
- **RAG Evaluation Dashboard**: Computes real **Precision@K**, **Recall@K**, **MRR**, and **Context Relevance** on repository-grounded queries with before/after reranking comparison charts.

## Project Structure

```text
codetrace/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, CORS, rate limiting, error handling
│   │   ├── api/routes.py        # All REST + SSE API endpoints
│   │   ├── core/                # config, logging (secret-redacting), security
│   │   ├── database/sqlite.py   # SQLite schema & connection manager
│   │   ├── models/schemas.py    # Pydantic v2 request/response models
│   │   ├── ingestion/           # file_filter, github_client, pipeline
│   │   ├── parsing/             # models, ast_parser (Tree-sitter + Python AST)
│   │   ├── chunking/            # ast_chunker
│   │   ├── embeddings/          # FastEmbed / HuggingFace / Gemini / local fallback
│   │   ├── retrieval/           # qdrant_store, bm25_index, reranker, hybrid
│   │   ├── graphrag/            # builder, neo4j_store, sqlite_store, service
│   │   ├── agents/              # llm_provider, orchestrator
│   │   ├── investigation/       # stack_trace parser, bug investigator, impact analyzer
│   │   └── evaluation/          # metrics, auto dataset, rerank comparison, RAGAS hook
│   ├── tests/test_codetrace.py  # Unit & end-to-end integration tests
│   ├── Dockerfile
│   ├── pytest.ini
│   ├── requirements.txt
│   └── requirements-optional.txt
├── frontend/
│   ├── src/
│   │   ├── components/          # Sidebar, CodeViewer (Monaco), GraphCanvas (React Flow), Common
│   │   ├── pages/               # Dashboard, Repositories, Assistant, BugInvestigation,
│   │   │                        # DependencyExplorer, ImpactAnalysis, Evaluation, Settings
│   │   ├── services/api.ts      # Typed REST client with session isolation
│   │   ├── types/index.ts       # Domain TypeScript interfaces
│   │   ├── App.tsx
│   │   └── index.css
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── package.json
│   └── vite.config.ts
├── docs/
│   ├── architecture.md
│   ├── api.md
│   └── demo-workflow.md
├── data/                        # Runtime DB & repos (gitignored)
├── .env.example
├── .gitignore
├── docker-compose.yml
└── README.md
```

## Quick Start (Local Development)

### 1. Configure Environment
```bash
cp .env.example .env
# Optional: Add GEMINI_API_KEY and GITHUB_TOKEN inside .env
```
### 2. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
```

**Activate virtual environment:**

Windows PowerShell:
```powershell
.\.venv\Scripts\Activate.ps1
```

Windows CMD:
```cmd
.venv\Scripts\activate.bat
```

macOS/Linux:
```bash
source .venv/bin/activate
```

**Install dependencies and start backend:**

```bash
pip install -r requirements.txt

# Optional: install neural local embeddings / cross-encoder / RAGAS
# pip install -r requirements-optional.txt

uvicorn app.main:app --reload --port 8000
```

API docs: `http://localhost:8000/docs`

### 3. Frontend (React + TypeScript + Vite)
```bash
cd frontend
npm install
npm run dev
```
UI: `http://localhost:5173`

## Quick Start (Docker Compose with Neo4j + Qdrant)

```bash
cp .env.example .env
# Add GEMINI_API_KEY to .env for LLM synthesis
docker compose up --build
```
- Frontend UI: `http://localhost:3000`
- Backend API: `http://localhost:8000/docs`
- Neo4j Browser: `http://localhost:7474` (`neo4j` / `codetrace_password`)
- Qdrant Dashboard: `http://localhost:6333/dashboard`

## Environment Variables

See `.env.example` for the full list:

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini`, `openai_compatible`, or `none` |
| `GEMINI_API_KEY` | *(empty)* | Google Gemini API key (required for AI synthesis) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model name |
| `OPENAI_API_KEY` | *(empty)* | Key for OpenAI-compatible endpoints |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `EMBEDDING_PROVIDER` | `auto` | `auto`, `fastembed`, `huggingface`, or `gemini` |
| `QDRANT_URL` | *(empty)* | Empty = embedded local disk; set URL for Qdrant server |
| `NEO4J_URI` | `bolt://localhost:7687` | Neo4j Bolt URI |
| `NEO4J_USER` / `NEO4J_PASSWORD` | `neo4j` / `codetrace_password` | Neo4j credentials |
| `GITHUB_TOKEN` | *(empty)* | Optional token for higher GitHub API rate limits |
| `MAX_UPLOAD_SIZE_MB` | `50` | Max ZIP upload size |
| `ENABLE_SESSION_ISOLATION` | `true` | Scopes data by `X-Session-Id` header |

## Running Tests

```bash
cd backend
python -m pytest -v
```

Frontend build check:

```bash
cd frontend
npm run build
```

## Security Notes

- Uploaded source code is **never executed**.
- ZIP extraction defends against path traversal (zip-slip), symlinks, and zip-bombs.
- `.env`, private keys, credentials files, and binary assets are excluded during ingestion.
- Detected secrets are automatically redacted from logs and LLM prompts.
- Repository code passed to LLMs is delimited inside `<untrusted_repo_code>` blocks with prompt-injection pattern neutralization.
- Session isolation scopes all queries, vectors, and graph nodes via `X-Session-Id`.

## Documentation

- [Architecture Overview](docs/architecture.md)
- [API Reference](docs/api.md)
- [Demo Workflow](docs/demo-workflow.md)
