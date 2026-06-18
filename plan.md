# SwitchScope — RAG + MCP Engineering Copilot Plan

## TL;DR
Greenfield Python/React app for Medium Voltage Switchgear engineering docs. FastAPI backend
ingests customer specs / quotes / BOM / drawings / notes, chunks them, embeds into ChromaDB
(per-type collections), and exposes 5 search tools as a **real MCP server** (reusable from
Claude Desktop, Cursor, etc.). A multi-provider LLM agent (OpenAI / Gemini / Claude /
opencode-go — your choice) calls those tools, formats structured answers with **verified**
citations. A React frontend is served by the backend and displayed in a **native desktop
window via PyWebView** (Edge WebView2) for a single-click Windows app experience.
All paths + provider config in `config.json`.

## Key architectural decisions
- **Hybrid search (BM25 + vector + cross-encoder reranker)** — engineering docs need exact
  match for part numbers, ratings, standards (IEC 62271, 12kV, etc.); pure vector misses these.
- **Real MCP server** via MCP Python SDK (FastMCP) — same 5 tools serve our agent AND external
  MCP clients (Claude Desktop, Cursor). Not just "MCP-style" branding.
- **Multi-provider LLM abstraction** — no LangChain; a thin provider interface supports
  OpenAI, Gemini, Claude, opencode-go. No local Ollama (hosted APIs only).
- **Citation verification post-check** — every cited excerpt is substring-verified against
  retrieved chunks before returning. Hallucinated citations are dropped/flagged.
- **Async ingestion + job tracking** — large folders never block HTTP; sqlite job table +
  `GET /api/jobs/{id}` for progress.
- **Embedding cache** — sqlite `{content_hash → embedding}`; saves API cost on re-syncs.
- **Parent-document retrieval** — small chunks for retrieval, larger parent passage sent to
  LLM. Better answers, same index size.
- **React (Vite) + PyWebView desktop shell** — browser-first components, packaged as a single-click native Windows app. `start-all.bat` builds the frontend and opens the desktop window.
- **API key backend-only** — never stored in frontend localStorage.
- **SSE streaming** in MVP — required for chat UX.
- **File-watcher (watchdog)** — auto-ingest on `data/*` changes; Sync button stays for forced
  re-sync and orphan cleanup.
- **Deleted-file handling** — sync diffs disk vs ChromaDB metadata; removes orphan chunks.
- **Eval harness against real docs** — golden Q&A set built from real customer specs /
  quotes / BOM; pytest suite reports retrieval recall@5, answer faithfulness, citation accuracy.

---

## Phase 1 — Foundation, Config & Scaffolding

1. Folder structure: `backend/`, `frontend/`, `data/{specs,quotes,bom,drawings,notes}`,
   `backend/tests/eval/`, `backend/tests/fixtures/`
2. `backend/config.json` (gitignored) — see Phase 8 template
3. `backend/app/config.py` — Pydantic Settings; validates config; supports env override
4. `backend/app/schemas.py` — Pydantic models for every API request/response + internal
   dataclasses (ExtractedPage, Chunk, RetrievedChunk, ToolResult, JobStatus, etc.)
5. `backend/requirements.txt` — fastapi, uvicorn[standard], chromadb, openai, google-generativeai,
   anthropic, mcp, pymupdf, python-docx, openpyxl, tiktoken, python-multipart, pydantic-settings,
   structlog, rank-bm25, sentence-transformers, watchdog, sqlite-utils, sse-starlette
6. `backend/app/main.py` — FastAPI app factory, CORS, structlog middleware, request IDs,
   mounts MCP HTTP transport at `/mcp`, mounts routers
7. `backend/app/api/health.py` — `GET /api/health` → checks ChromaDB reachable, provider key
   valid, returns per-collection counts
8. `setup.bat` (root) — creates venv, installs deps, creates `data/` folders, seeds
   `config.json` from `config.example.json`, runs first sync
9. `.gitignore` — `config.json`, `chromadb/`, `venv/`, `data/`, `*.log`, `node_modules/`

**Verification**: `setup.bat` runs clean; `uvicorn app.main:app` starts; `GET /api/health`
returns 200 with collection counts (all 0).

---

## Phase 2 — Document Ingestion Pipeline

### 2a. Extractors (`backend/app/ingestion/extractors/`)
- `pdf_extractor.py` — PyMuPDF; page-by-page text; preserves markdown tables; records
  page_number; reads PDF metadata (title, author) into metadata
- `docx_extractor.py` — python-docx; paragraphs + tables; tracks heading hierarchy as
  `section` (e.g., "1.2 > Electrical Characteristics")
- `excel_extractor.py` — openpyxl; each sheet → tabular text block; sheet name as section;
  preserves header row
- `txt_extractor.py` — plain read; double-newline splits
- `drawing_extractor.py` — DWG/DXF/PDF-as-image: extracts filename + any readable title-block
  text; if none, indexes filename + doc_type as a stub so drawings are at least searchable
- Base `extractor.py` — abstract class + dispatcher by extension

Unified output: `list[ExtractedPage(text, page_number, section, source_file, doc_type,
project, extra_metadata)]`

### 2b. Chunker (`backend/app/ingestion/chunker.py`)
- 600-token target, 100-token overlap, tiktoken (`cl100k_base`)
- Never split mid-table (detect markdown table blocks, keep whole)
- Preserve section header in each chunk's metadata
- **Parent-document chunking**: small chunk (600 tok) for retrieval + parent passage
  (~1500 tok surrounding context) stored as `parent_text` in metadata
- Output: `Chunk(text, parent_text, metadata{file_name, doc_type, page_number, section,
  chunk_index, content_hash, project})`

### 2c. Pipeline (`backend/app/ingestion/pipeline.py`)
- `ingest_folder(folder_path, doc_type, project)` and `ingest_file(...)`
- Content-hash idempotency (skip if hash already in collection)
- **Deleted-file diff**: list ChromaDB `source_file` values for collection; delete chunks
  for files no longer on disk
- **Async**: runs via FastAPI BackgroundTasks; writes status/progress to sqlite job store
- Returns ingestion report: files processed, chunks created, skipped, deleted, errors

### 2d. Job store (`backend/app/jobs/store.py`)
- sqlite `jobs(id, type, status, progress, total, errors, started_at, finished_at, result)`
- `create_job`, `update_job`, `get_job`

**Verification**: Drop a real customer spec PDF in `data/specs/`; trigger sync via API;
confirm chunks + parent_text appear in ChromaDB; remove the file; re-sync; confirm chunks
removed.

---

## Phase 3 — RAG / Vector Layer (hybrid + cache + reranker)

### 3a. ChromaDB (`backend/app/rag/vector_store.py`)
- 5 persistent collections: `specs`, `quotes`, `bom`, `drawings`, `notes` at configured path
- Unified metadata schema across all collections: `{file_name, doc_type, page_number,
  section, content_hash, project, chunk_index, parent_text}`
- `upsert_chunks(chunks, collection)`, `query(collection, query, n_results, filters)`,
  `list_files(collection)`, `delete_by_file(collection, file_name)`

### 3b. Embedder + cache (`backend/app/rag/embedder.py`)
- Primary: OpenAI `text-embedding-3-small`
- Fallback: `sentence-transformers/all-MiniLM-L6-v2` when `offline_mode: true`
- **Embedding cache**: sqlite `{content_hash, provider, model, embedding (blob)}`; lookup
  before any API call; batch embedding with rate-limit retry

### 3c. BM25 index (`backend/app/rag/bm25_index.py`)
- Per-collection in-memory `rank_bm25.BM25Okapi`, persisted to disk (pickle) on rebuild
- Rebuild on ingestion; tokenized on whitespace + simple engineering tokens
- `query(collection, query, k)` → top-k by BM25 score

### 3d. Reranker (`backend/app/rag/reranker.py`)
- Cross-encoder: `bce-reranker-base_v1` (or `ms-marco-MiniLM-L-6-v2` as lighter fallback)
- Takes vector+BM25 merged top-20 → reranks → returns top-5

### 3e. Retriever (`backend/app/rag/retriever.py`)
- `retrieve(collection, query, n_results=5, filters=None)` → `list[RetrievedChunk]`
- Pipeline: vector top-20 ∪ BM25 top-20 → dedupe → reranker → top-k
- Each `RetrievedChunk`: text, parent_text, file_name, doc_type, page_number, section,
  relevance_score, source_score (vector|bm25|both)
- Supports metadata filters: `{file_name, section, project}`

**Verification**: Index a real BOM spreadsheet; query "rated voltage" → confirm exact
match ranks above semantic paraphrase; query a part number → confirm BM25 surfaces it
even if vector missed.

---

## Phase 4 — MCP Tool Layer (real MCP server)

### 4a. MCP server (`backend/app/mcp/server.py`)
- Uses MCP Python SDK (`FastMCP`)
- Registers 5 tools: `search_specs`, `search_quotes`, `search_bom`, `search_drawings`,
  `search_notes` — each takes `query: str` and optional `filters: dict`
- Each returns `list[ToolResult{text, parent_text, file_name, section, page_number,
  excerpt, relevance_score}]`
- Runs in two transports:
  - **stdio** (`python -m app.mcp.server`) → register in Claude Desktop / Cursor config
  - **HTTP** mounted on FastAPI at `/mcp` → used by our internal agent and remote clients

### 4b. Tool registry / provider bridge (`backend/app/mcp/tool_registry.py`)
- Single source of truth for tool schemas (name, description, params, returns)
- Translates to provider-specific function-calling formats: OpenAI tools schema,
  Gemini `FunctionDeclaration`, Claude `tools`, opencode-go format
- Provider-agnostic dispatch loop in agent

**Verification**:
1. Add `backend/app/mcp/server.py` to Claude Desktop `claude_desktop_config.json`;
   ask Claude Desktop "search specs for bus rating" → get structured results.
2. Call `search_specs("bus rating")` directly via stdio → structured result returned.

---

## Phase 5 — LLM Agent (multi-provider + citation verification)

### 5a. Provider abstraction (`backend/app/llm/providers/`)
- `base.py` — `LLMProvider` interface: `chat(messages, tools, stream) → AsyncIterator[Event]`
- `openai_provider.py`, `gemini_provider.py`, `claude_provider.py`, `opencode_provider.py`
- Each implements: streaming, tool-call emission, tool-result ingestion
- Factory selects provider from `config.llm.provider`

### 5b. Prompts (`backend/app/llm/prompts.py`)
System prompt:
> "You are an Engineering Document Copilot for Medium Voltage Switchgear projects. You
> answer ONLY from provided documents. You must always cite sources as
> `File: <filename> | Section: <section> | Page: <page> | Excerpt: <excerpt>`. You must
> never assume missing electrical values. Priority of truth: Customer Specs > Drawings >
> BOM > Quotes > Notes. If multiple sources conflict, surface the conflict and cite each."

### 5c. Agent (`backend/app/llm/agent.py`)
`run_agent(user_message, conversation_history, project) → AsyncIterator[StreamEvent]`:
1. Build messages: system + history + user
2. **Context-window budget**: cap retrieved-chunk tokens to `config.max_context_tokens`
3. Stream via provider with all 5 tools registered
4. Loop: tool_call → execute via MCP tools → append result → re-stream (max 5 iterations)
5. **Citation verification post-check** (in `verify_citations.py`):
   - Parse `File: ... | Section: ... | Excerpt: ...` from final answer
   - For each citation, verify excerpt is a substring (fuzzy, 85% similarity) of a
     retrieved chunk from that file
   - Drop citations that fail; flag answer with `[unverified]` if any dropped
6. If no chunks retrieved by any tool call → "Not found in project documents"
7. Stream structured output: `{answer, evidence[], engineering_notes, verified: bool}`

### 5d. Conversation store (`backend/app/conversations/store.py`)
- sqlite `conversations(id, title, created_at, updated_at, project)` +
  `messages(id, conversation_id, role, content, sources_json, created_at)`
- `create_conversation`, `append_message`, `list_conversations`, `get_conversation`

**Verification**: With provider=openai, ask "What is the bus rating?" → streamed answer
with verified citation. Switch provider=claude in config → same question → same shape
output. Ask a question where you inject a fake citation in the LLM raw output → confirm
it's dropped/flagged by the verifier.

---

## Phase 6 — FastAPI Endpoints

`backend/app/api/chat.py`:
- `POST /api/chat` — body `{message, conversation_id?, project?}`; SSE stream of
  `{type: "token|tool_call|evidence|done", ...}`; persists final result to conversation store

`backend/app/api/documents.py`:
- `POST /api/ingest` — `{doc_type, folder_path?}` → creates job, returns `{job_id}`
- `POST /api/upload` — multipart file + `doc_type` → creates job, returns `{job_id}`
- `GET /api/documents` — per-collection indexed files with `{file_name, chunk_count,
  last_indexed, project}`
- `DELETE /api/documents/{file_name}` — removes file's chunks from all collections

`backend/app/api/sync.py`:
- `POST /api/sync` — `{project?}` → triggers all 5 folders, returns `{job_id}`

`backend/app/api/jobs.py`:
- `GET /api/jobs/{id}` → `{status, progress, total, errors, result}`
- `GET /api/jobs` → list recent

`backend/app/api/conversations.py`:
- `GET /api/conversations`, `GET /api/conversations/{id}`,
  `DELETE /api/conversations/{id}`

All endpoints use Pydantic schemas from `app/schemas.py`; `/docs` auto-generated.

**Verification**: curl each endpoint; confirm 200 + correct schema; trigger a large-folder
sync → `/api/jobs/{id}` progresses from `pending → running → done`.

---

## Phase 7 — React Frontend (Vite + TS + Tailwind)

Stack: Vite + React 18 + TypeScript + TailwindCSS + TanStack Query + Zustand + Radix UI
+ react-markdown + lucide-react

### Components (`frontend/src/components/`)
- `ChatWindow` — streams tokens, renders Answer / Evidence / Engineering Notes distinctly;
  source cards collapsible; **click-through citation** opens source file at page via
  `file://` deep link (or `POST /api/documents/open` for safety)
- `MessageInput` — textarea + send; shows active provider/model
- `DocumentSidebar` — per-category file list, chunk counts, last-synced; delete button per file
- `UploadPanel` — drag-drop, doc_type selector, project selector, progress bar from job status
- `SyncButton` — triggers `/api/sync`, polls job, progress toast
- `ConversationsSidebar` — history list, click to load
- `StreamingMessage` — renders SSE stream with cursor
- `CitationBadge` — `[verified]` / `[unverified]` indicator per citation

### Pages (`frontend/src/pages/`)
- `ChatPage` — sidebar left (conversations + documents), chat right
- `SettingsPage` — paths, provider, model, top_k, chunk params; **no API key field** (keys
  backend-only); shows current backend config via `GET /api/health`

### API client (`frontend/src/api/client.ts`)
- Typed wrappers for all endpoints
- SSE consumer using `fetch` + `ReadableStream` (or `EventSource`) for `/api/chat`
- TanStack Query hooks for documents/conversations/jobs

**Verification**: Load app → upload real BOM xlsx → sync (see progress) → ask
"what's the rated voltage in the BOM?" → streamed answer with verified citation card;
click citation → opens the xlsx at the right sheet.

---

## Phase 8 — Windows Integration, Config & File-watcher

`backend/config.example.json` (committed; user copies to `config.json`):
```json
{
  "data_paths": {
    "specs":    "C:/Switchgear/data/specs",
    "quotes":   "C:/Switchgear/data/quotes",
    "bom":      "C:/Switchgear/data/bom",
    "drawings": "C:/Switchgear/data/drawings",
    "notes":    "C:/Switchgear/data/notes"
  },
  "chromadb_path": "C:/Switchgear/chromadb",
  "project": "default",
  "llm": {
    "provider": "openai",
    "openai":    { "api_key": "", "model": "gpt-4o" },
    "gemini":    { "api_key": "", "model": "gemini-2.0-flash" },
    "claude":    { "api_key": "", "model": "claude-3-7-sonnet-latest" },
    "opencode":  { "api_key": "", "model": "opencode-go/glm-5.2", "base_url": "" }
  },
  "embedding": {
    "provider": "openai",
    "model": "text-embedding-3-small",
    "cache_path": "C:/Switchgear/cache/embeddings.db"
  },
  "reranker": { "model": "bce-reranker-base_v1" },
  "offline_mode": false,
  "chunk_size_tokens": 600,
  "chunk_overlap_tokens": 100,
  "parent_chunk_tokens": 1500,
  "retrieval_top_k": 5,
  "retrieval_candidate_k": 20,
  "max_context_tokens": 12000,
  "watch_data_folders": true
}
```

Scripts:
- `backend/start.bat` — venv, install, `uvicorn app.main:app --port 8000 --reload`
- `frontend/start.bat` — `npm install`, `npm run dev`
- `setup.bat` (root) — orchestrates both + first sync + seeds config

File-watcher (`backend/app/ingestion/watcher.py`):
- `watchdog` observes `data/*`; on create/modify → enqueue ingest_file job; on delete →
  delete-by-file from collection. Debounced 2s.

---

## Phase 9 — Evaluation, Observability & Hardening

### 9a. Eval harness (`backend/tests/eval/`)
- `golden_set.json` — 15–20 Q&A pairs curated from real customer specs / quotes / BOM;
  each entry: `{question, expected_files[], expected_answer_keywords[], expected_doc_type}`
- `run_eval.py` — runs each question through the full pipeline (retrieve + agent), records:
  - Retrieval recall@5 (did expected_files appear in top-5?)
  - Citation accuracy (are cited files in expected_files?)
  - Answer faithfulness (do expected_keywords appear? is answer free of unverified claims?)
  - Citation verification pass-rate
- Outputs `eval_report.json` + markdown table; runnable as pytest: `pytest tests/eval/`

### 9b. Observability (`backend/app/observability/`)
- `structlog` with JSON output, request IDs, correlation IDs
- Per-query log: provider, model, tokens in/out, tool calls made, chunks retrieved,
  citations verified/dropped, latency breakdown
- Cost tracker: sums token cost per provider; exposed via `GET /api/health`

### 9c. Error handling strategy
- Extractor errors → log + skip file + report in job errors list (don't fail whole job)
- Provider rate-limit → exponential backoff with jitter (max 3 retries)
- ChromaDB errors → propagate as 503 with retry hint
- Citation verification failure → still return answer with `[unverified]` flag (never silent)

### 9d. Token / cost budget
- `max_context_tokens` caps LLM input
- `max_tokens_per_query` caps total spend; query rejected if exceeded
- Per-conversation token counter

**Verification**:
- `pytest tests/eval/` produces report with recall@5 ≥ 0.7 baseline
- Tail structured logs during a query → see full trace with timings
- Simulate provider 429 → confirm backoff and recovery
- Inject a fake citation via test prompt → confirm `[unverified]` flag in output

---

## Relevant Files (to be created)

**Backend:**
- `backend/app/main.py`, `config.py`, `schemas.py`, `observability/logging.py`
- `backend/app/api/{health,chat,documents,sync,jobs,conversations}.py`
- `backend/app/ingestion/{pipeline,chunker,watcher}.py`
- `backend/app/ingestion/extractors/{base,pdf,docx,excel,txt,drawing}_extractor.py`
- `backend/app/rag/{vector_store,embedder,bm25_index,reranker,retriever}.py`
- `backend/app/mcp/{server,tool_registry}.py`
- `backend/app/llm/prompts.py`, `agent.py`, `verify_citations.py`
- `backend/app/llm/providers/{base,openai,gemini,claude,opencode}_provider.py`
- `backend/app/conversations/store.py`, `backend/app/jobs/store.py`
- `backend/requirements.txt`, `backend/config.example.json`, `backend/start.bat`
- `backend/tests/eval/{golden_set.json,run_eval.py,test_eval.py}`

**Frontend:**
- `frontend/src/{App.tsx,main.tsx}`
- `frontend/src/pages/{ChatPage,SettingsPage}.tsx`
- `frontend/src/components/{ChatWindow,MessageInput,DocumentSidebar,UploadPanel,
  SyncButton,ConversationsSidebar,StreamingMessage,CitationBadge}.tsx`
- `frontend/src/api/client.ts`
- `frontend/src/store/{chat,documents,conversations}.ts` (Zustand)
- `frontend/src/hooks/{useChatStream,useDocuments,useJobs}.ts` (TanStack Query)
- `frontend/package.json`, `frontend/start.bat`

**Root:**
- `setup.bat`, `.gitignore`, `README.md`

---

## Verification (End-to-End)
1. `setup.bat` creates venvs, installs, seeds config, opens ports 8000 + 5173 cleanly
2. Drop real customer spec PDF + quote DOCX + BOM XLSX into `data/{specs,quotes,bom}`
3. Watcher auto-ingests within 2s OR click Sync → `/api/jobs/{id}` shows progress
4. Ask: "What is the rated voltage of the switchgear?" → streamed answer, citation card
   shows `[verified]`, click opens the spec PDF at the right page
5. Ask: "Show me the busbar section from the BOM" → answer cites BOM xlsx with sheet name
6. Ask across doc types: "What's the bus rating?" → answer prioritizes specs > drawings >
   BOM > quotes > notes per system prompt
7. Ask a question with no matching data → "Not found in project documents"
8. Remove a file from `data/specs/` → watcher removes its chunks; subsequent queries no
   longer cite it
9. Switch `config.llm.provider` from openai → claude → same question → same shape output
10. Register MCP server in Claude Desktop → ask same question there → identical citations
11. `pytest tests/eval/` → report with recall@5, citation accuracy, faithfulness metrics
12. Tail logs during a query → full structured trace with timings + cost

---

## Decisions
- **ChromaDB over FAISS** — persistent, no server, queryable metadata filters
- **Hybrid search (BM25 + vector + cross-encoder reranker)** — engineering docs need exact
  match for ratings, part numbers, standards
- **Real MCP server (MCP Python SDK)** — same 5 tools serve our agent + Claude Desktop +
  Cursor; single source of truth for tool schemas
- **Multi-provider LLM via thin abstraction** — OpenAI / Gemini / Claude / opencode-go;
  no LangChain; no local Ollama (hosted APIs only)
- **Citation verification** — substring + fuzzy check; hallucinated citations dropped/flagged
- **Parent-document retrieval** — small chunk for retrieval, parent passage for LLM context
- **Async ingestion + sqlite job store** — no HTTP timeouts on large folders; UI progress
- **Embedding cache (sqlite)** — saves cost on re-syncs
- **File-watcher (watchdog) + orphan cleanup** — always-fresh index without manual sync
- **Conversation persistence (sqlite)** — survives restarts, enables history sidebar
- **API key backend-only** — never in frontend localStorage
- **SSE streaming chat** — required for chat UX
- **Click-through citations** — open source file at page
- **Eval harness against real customer docs** — measurable retrieval + answer quality
- **structlog + cost tracking** — debuggable, observable, cost-aware
- **React (Vite) not Electron for MVP** — browser-first; Electron wrapper can be added later
- **No LangChain/LlamaIndex** — direct SDKs + ChromaDB + BM25 keep deps minimal & debuggable

## Out of Scope (MVP)
- Electron packaging (browser MVP; wrap later)
- Drawing OCR / image analysis (filename + title-block text only)
- User authentication / multi-user
- Multi-project per install (single `project` field in config for MVP)
- Local LLM (Ollama) — hosted APIs only (OpenAI / Gemini / Claude / opencode-go)
- Docker / dev-container (Windows-native MVP)
- Vector DB migration (ChromaDB is sticky for MVP; pgvector/Qdrant later if needed)
