# CodeTrace – AI-Powered Code Investigation Assistant

CodeTrace is an AI-powered tool designed to help developers understand, explore, and debug unfamiliar codebases.

Instead of manually searching through multiple files to understand how a project works, developers can ask questions in natural language and receive context-aware answers backed by relevant code references.

It combines code structure analysis, AI-powered search, and knowledge graphs to make software investigation faster and easier.

## Key Features

- **Repository Analysis:** Upload a ZIP file or connect a public GitHub repository to explore its codebase.
- **Code Understanding:** Automatically analyzes code structure, functions, classes, and dependencies across multiple programming languages.
- **AI Code Assistant:** Ask questions about a codebase and get answers with relevant files and source references.
- **Bug Investigation:** Analyze stack traces and investigate potential causes of errors using related code.
- **Impact Analysis:** Understand how changes to a function, class, or module may affect other parts of the project.
- **Dependency Visualization:** Explore relationships between files, functions, classes, and modules through an interactive knowledge graph.
- **RAG Evaluation Dashboard:** Evaluate search quality using metrics such as Precision@K, Recall@K, and MRR.

## Tech Stack

| Category | Technologies |
|---|---|
| Programming Languages | Python, TypeScript |
| Backend | FastAPI |
| Frontend | React, TypeScript, Vite |
| AI / LLM | Google Gemini API (OpenAI-compatible optional) |
| Code Parsing | Tree-sitter, Python AST |
| RAG & Retrieval | Qdrant, BM25, RRF, Reranking |
| Knowledge Graph | Neo4j (optional), SQLite (fallback) |
| Visualization | React Flow, Monaco Editor |
| Testing | Pytest |

## How It Works

1. **Repository Ingestion:** The user uploads a codebase or provides a GitHub repository URL.
2. **Code Analysis:** The system parses source files and identifies functions, classes, imports, and dependencies.
3. **Knowledge Processing:** Code is divided into meaningful chunks and indexed for semantic and keyword-based search.
4. **Context Retrieval:** Relevant code is retrieved using a hybrid search approach and knowledge graph relationships.
5. **AI Investigation:** The retrieved context is passed to the AI assistant to generate relevant explanations and debugging suggestions.

## Project Structure

```text
codetrace/
├── backend/       # FastAPI backend and AI/RAG pipeline
├── frontend/      # React and TypeScript application
├── docs/          # Architecture, API and demo documentation
├── .env.example   # Environment configuration template
├── docker-compose.yml
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.10+
- Node.js and npm
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/githsneha/codetrace.git
cd codetrace
```

### 2. Configure Environment

Copy the example environment file:

```bash
cp .env.example .env
```

On Windows Command Prompt, use:

```cmd
copy .env.example .env
```

Add your Gemini API key to `.env` if you want to use AI-generated responses.

### 3. Start the Backend

```bash
cd backend
python -m venv .venv
```

Activate the environment:

**Windows PowerShell**
```powershell
.\.venv\Scripts\Activate.ps1
```

**Windows CMD**
```cmd
.venv\Scripts\activate.bat
```

**macOS / Linux**
```bash
source .venv/bin/activate
```

Install dependencies and start the server:

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Backend API: http://localhost:8000

API Documentation: http://localhost:8000/docs

### 4. Start the Frontend

Open a new terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:5173

### Optional: Docker Setup

You can also start the application using Docker Compose:

```bash
docker compose up --build
Frontend: http://localhost:3000
Backend API docs: http://localhost:8000/docs
Neo4j Browser: http://localhost:7474
Qdrant Dashboard: http://localhost:6333/dashboard
```

## Running Tests

From the backend directory (with the virtual environment activated):

```bash

python -m pytest -v
```

To check the frontend build:

```bash
cd frontend
npm run build
```

## Security

- Uploaded source code is analyzed, not executed.
- ZIP uploads include protection against unsafe archive extraction.
- Sensitive files and credentials are excluded from code ingestion.
- Session isolation helps keep repository data separate between sessions.

## Documentation

- [Architecture Overview](docs/architecture.md)
- [API Reference](docs/api.md)
- [Demo Workflow](docs/demo-workflow.md)

## Author

**Sneha Nalawade**

[GitHub](https://github.com/githsneha)
