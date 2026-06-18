# SwitchScope

RAG + MCP Engineering Copilot for Medium Voltage Switchgear projects.

Answers engineering questions from your customer specs, quotes, BOM, drawings,
and notes — with **verified citations**. Built as a real **MCP server** (reusable
in Claude Desktop / Cursor) plus a FastAPI backend + React frontend, packaged
as a single-click **Windows desktop app**.

## Quick Start (Windows Desktop App)

Double-click **`start-all.bat`** in the project root. It will:
1. Create the backend Python virtual environment (if missing)
2. Install Python dependencies
3. Install frontend npm dependencies
4. Build the frontend
5. Launch SwitchScope as a **native desktop window** (powered by PyWebView / Edge WebView2)

The app window opens automatically. No browser needed.

## Manual / Developer Mode

If you prefer running backend and frontend separately in a browser:

```bat
:: Backend
cd backend && start.bat

:: Frontend (new terminal)
cd frontend && start.bat
```

Then open http://localhost:5173 in your browser.

## Packaging as Standalone EXE

Install PyInstaller in the backend venv, then:

```bat
cd backend
venv\Scripts\activate
pip install pyinstaller
pyinstaller --onefile --windowed --name SwitchScope --add-data "..\frontend\dist;frontend\dist" desktop.py
```

This produces `backend\dist\SwitchScope.exe`. Copy it anywhere and run it.

## Using the MCP Server in Claude Desktop

1. Copy `claude_desktop_config.example.json` to your Claude Desktop config
   location (`%APPDATA%\Claude\claude_desktop_config.json` on Windows)
2. Edit paths to match your install
3. Restart Claude Desktop
4. Ask Claude: "search specs for bus rating" — it will call SwitchScope's
   `search_specs` tool and return structured results with citations

## Key Files

- `backend/desktop.py`                 PyWebView desktop launcher (starts backend + opens native window)
- `start-all.bat`                      One-click desktop launcher
- `setup.bat`                          Bootstrap venvs/folders/config (run once)
- `backend/start.bat`                  Backend only
- `frontend/start.bat`                 Frontend dev server only
- `backend/app/main.py`                FastAPI app factory; serves built frontend static files in desktop mode
- `backend/mcp/server.py`              MCP stdio server

## Architecture

```
backend/
  app/
    main.py              FastAPI app factory (CORS, structlog, lifespan, MCP mount)
    config.py            Pydantic Settings — loads config.json
    schemas.py           All Pydantic models (API + internal)
    api/                 REST endpoints (chat SSE, documents, sync, jobs, conversations, health)
    ingestion/           Extractors (PDF/DOCX/Excel/TXT/Drawing) + chunker + pipeline + watcher
    rag/                 ChromaDB vector store + embedder (cached) + BM25 + reranker + hybrid retriever
    mcp/                 Real MCP server (FastMCP) + tool registry (provider-agnostic schemas)
    llm/                 Agent loop + prompts + citation verifier
      providers/         OpenAI / Claude / Gemini / opencode-go (OpenAI-compatible)
    conversations/       SQLite conversation persistence
    jobs/                SQLite async job tracking
    observability/       structlog + cost tracker
  config.example.json    Template — copy to config.json and fill in API keys
  requirements.txt
  start.bat
  desktop.py             Desktop launcher (PyWebView)

frontend/
  src/
    api/client.ts        Typed fetch wrappers + SSE chat consumer
    store/chat.ts        Zustand chat state
    components/          ChatWindow, MessageInput, DocumentSidebar, UploadPanel,
                        SyncButton, ConversationsSidebar, StreamingMessage, CitationBadge
    pages/               ChatPage, SettingsPage
  start.bat

data/                    Your documents (gitignored)
  specs/    Customer specifications (PDF, DOCX)
  quotes/   Commercial quotes
  bom/      Bills of Materials (XLSX)
  drawings/ DWG / DXG / PDF drawings
  notes/    Engineering notes (TXT, MD)
```

## Key Features

- **Hybrid search**: BM25 (exact match for part numbers, ratings, standards) +
  vector (semantic) + cross-encoder reranker → top-k
- **Parent-document retrieval**: small chunks for precise retrieval, larger
  parent passage sent to LLM for richer context
- **Citation verification**: every cited excerpt is fuzzy-matched against
  retrieved chunks; hallucinated citations are dropped/flagged `[unverified]`
- **Real MCP server**: the same 5 search tools (`search_specs`, `search_quotes`,
  `search_bom`, `search_drawings`, `search_notes`) serve our agent AND external
  MCP clients (Claude Desktop, Cursor) via stdio or HTTP at `/mcp`
- **Multi-provider LLM**: switch between OpenAI / Gemini / Claude / opencode-go
  by changing one config field — same tool-calling loop, same output shape
- **SSE streaming**: chat tokens stream in real-time; tool calls + evidence
  appear as they happen
- **Embedding cache**: SQLite `{content_hash → embedding}` saves API cost on
  re-syncs
- **File-watcher**: drop a file into `data/specs/` → auto-ingested within 2s;
  delete a file → its chunks are removed from the index
- **Async ingestion + job tracking**: large folders never block HTTP; poll
  `GET /api/jobs/{id}` for progress
- **Conversation persistence**: SQLite-backed; survives restarts

## Configuration

All settings live in `backend/config.json` (gitignored). See
`backend/config.example.json` for the full template. Key fields:

| Field | Description |
|---|---|
| `llm.provider` | `openai` / `gemini` / `claude` / `opencode` |
| `llm.{provider}.api_key` | API key (backend-only, never sent to frontend) |
| `llm.{provider}.model` | Model name (e.g. `gpt-4o`, `claude-3-7-sonnet-latest`) |
| `embedding.model` | `text-embedding-3-small` (falls back to local if no key) |
| `chunk_size_tokens` | Retrieval chunk size (default 600) |
| `parent_chunk_tokens` | Parent passage size for LLM context (default 1500) |
| `retrieval_top_k` | Final results per query (default 5) |
| `retrieval_candidate_k` | Pre-rerank candidates (default 20) |
| `max_context_tokens` | LLM context budget (default 12000) |
| `watch_data_folders` | Auto-ingest on file change (default true) |

## API Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Liveness + config sanity + collection counts + costs |
| POST | `/api/chat` | SSE stream: tokens, tool calls, evidence, final result |
| POST | `/api/ingest` | Trigger folder ingestion (async job) |
| POST | `/api/upload` | Upload single file (async job) |
| POST | `/api/sync` | Ingest all 5 folders (async job) |
| GET | `/api/documents` | List indexed files per collection |
| DELETE | `/api/documents/{name}` | Remove file from index |
| GET | `/api/jobs/{id}` | Job status + progress |
| GET | `/api/jobs` | Recent jobs |
| GET | `/api/conversations` | List conversations |
| GET | `/api/conversations/{id}` | Conversation with messages |
| DELETE | `/api/conversations/{id}` | Delete conversation |
| ANY | `/mcp` | MCP HTTP transport (for remote MCP clients) |
| stdio | `python -m app.mcp.server` | MCP stdio transport (Claude Desktop) |

## Evaluation

```bat
cd backend
venv\Scripts\activate
pytest tests/eval/ -v
```

Reports retrieval recall@5, citation accuracy, and answer faithfulness against
a golden Q&A set. Add your own Q&A pairs to `tests/eval/golden_set.json`.

## Tech Stack

- **Backend**: FastAPI, ChromaDB, rank-bm25, sentence-transformers, tiktoken,
  OpenAI / Anthropic / Google SDKs, MCP Python SDK, structlog, watchdog
- **Desktop**: PyWebView (native Windows window using Edge WebView2)
- **Frontend**: Vite, React 18, TypeScript, TailwindCSS, Zustand,
  react-markdown, lucide-react
- **Storage**: ChromaDB (vectors), SQLite (jobs, conversations, embeddings cache, costs)

## License

Private / internal.
