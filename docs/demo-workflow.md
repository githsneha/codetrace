# CodeTrace Demo Workflow

1. **Start Backend & Frontend** (see `README.md`).
2. **Open `http://localhost:5173`** — verify live infrastructure badges in the sidebar footer and Settings page.
3. **Ingest a Repository**:
   - Navigate to **Repositories**.
   - Either upload a project `.zip` archive OR paste a public GitHub URL (e.g. a small FastAPI or Express repo).
   - Watch real-time progress: File scan → AST parsing → Chunking → Knowledge Graph → Embeddings → Qdrant.
4. **Inspect Code & Hybrid Search**:
   - Open the **File Explorer** tab to view source files in Monaco Editor.
   - Open **Hybrid Code Search** to compare `hybrid`, `vector`, and `bm25` retrieval scores side by side.
5. **Explore the Knowledge Graph**:
   - Navigate to **Dependency Explorer**.
   - Filter by `CALLS`, `IMPORTS`, `DEPENDS_ON`, or `INHERITS`.
   - Click any function/class node to inspect its signature and focus 2-hop neighbors.
6. **Run Impact Analysis**:
   - Click **Analyze Impact** from a node or open **Impact Analysis** directly.
   - Pick a core function/class and review direct callers, indirect dependents, affected files, and the risk score.
7. **Ask the AI Assistant**:
   - Open **AI Assistant** and ask: *"Where is authentication implemented?"* or *"Explain the execution flow of the main API."*
   - Expand **Retrieved Evidence** to inspect exact file paths, line ranges, scores, and graph paths.
8. **Investigate a Bug**:
   - Open **Bug Investigation**, paste a Python/JS/Java stack trace, and review parsed frames, non-confirmed hypotheses, GitHub context, and debugging steps.
9. **Evaluate Retrieval**:
   - Open **RAG Evaluation** and click **Run Real Evaluation** to inspect Precision@K, Recall@K, MRR, and the before/after reranking bar chart.
