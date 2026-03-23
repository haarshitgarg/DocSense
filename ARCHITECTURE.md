# DocSense — Architecture Decisions

Edit this file before implementation begins. Everything here is a decision point.

---

## Stack

| Component | Choice | Alternatives |
|---|---|---|
| Generation | Claude API (`claude-sonnet-4-6`) | `claude-haiku-4-5` (faster/cheaper), any Anthropic model |
| Embedding (one-time per PDF) | Ollama `nomic-embed-text` (local, CPU, 274MB) | sentence-transformers, Voyage AI |
| Vector store | ChromaDB (server mode, Docker) | sqlite-vec, Qdrant |
| PDF parsing | PyMuPDF (fitz ≥1.24) | pdfplumber, pypdf |
| Backend framework | FastAPI | Flask |
| Neovim UI | nui.nvim Layout (3-pane floating window) | snacks.win, raw nvim_open_win |
| PDF viewer | evince → zathura → xdg-open → text fallback | (priority order) |

**How it works:**
- Ollama is used **only for embeddings** — one-time per PDF, runs on CPU, ~274MB model
- Claude API handles all reasoning and answer generation — requires `ANTHROPIC_API_KEY` in `.env`
- Query flow: question → embed (Ollama) → retrieve chunks (ChromaDB) → Claude API (question + chunks) → streamed answer

---

## Backend API (FastAPI, port 8000)

```
GET  /health
GET  /documents
POST /ingest         { filepath, doc_id?, force? }
DELETE /documents/{doc_id}
POST /query          { query, doc_id?, n_results?, stream? }
```

- **Ingest**: synchronous in v1 (blocks until done; fine for occasional use)
- **Query**: SSE streaming by default (`stream: true`)
  - Events: `token` → `sources` → `done`
- **CORS**: `allow_origins=["*"]` — tighten for production deployment

---

## ChromaDB Collection Design

**One collection** named `docsense_chunks` (not per-document, not per-user).

Rationale: HNSW index is per-collection; one collection with `where={"doc_id": ...}` metadata
filter gives both per-doc and cross-doc search without index proliferation.

For future user isolation: add `user_id` metadata field + `where` filter.

---

## Chunking Strategy

Hardware docs need special treatment — register maps and tables must not be split mid-row.

### Chunk types

| Type | Method | Max tokens |
|---|---|---|
| `prose` | 512-token sliding window, 64-token overlap | 800 |
| `register_table` | Whole table as one chunk | 800 (split at row boundaries if exceeded) |
| `instruction_row` | One instruction per chunk | 800 |
| `section_summary` | Heading + first paragraph | 800 |

### Heading detection

PyMuPDF's `page.get_text("dict")` returns spans with font size and bold flags.
Top-2 font sizes that are bold → H1/H2 candidates. Heading stack is maintained across pages
to build the `section` metadata field (e.g. `"23 ADC > 23.6 Registers > 23.6.3 ADC_CR2"`).

### Boilerplate filtering

Skip text at `y < 50` or `y > page.rect.height - 50` (page headers/footers).

### Per-chunk metadata

```python
{
    "doc_id": str,       # filename slug — primary filter key
    "filename": str,
    "filepath": str,     # absolute path (for PDF opening from Neovim)
    "page": int,         # 1-indexed physical page number
    "section": str,      # "Ch > Sec > Subsec" from heading stack
    "chunk_type": str,   # prose | register_table | instruction_row | section_summary
    "chunk_index": int,
    "token_count": int,  # tiktoken cl100k_base
}
```

---

## Claude API Integration

- **SDK**: `anthropic` Python package (`pip install anthropic`)
- **Streaming**: `client.messages.stream(...)` with `claude-sonnet-4-6`
- **Model config**: set via `CLAUDE_MODEL` env var, default `claude-sonnet-4-6`
- **Context window**: Claude has 200K token context — we send up to 6 retrieved chunks (~4K tokens) + question, well within limits
- **SSE events from backend**: backend streams Claude's tokens as `event: token` SSE to Neovim

## Claude System Prompt (grounding rules)

1. Answer only from the provided context. If not in context, say so explicitly.
2. Use [N] citation notation referencing the source number.
3. Never hallucinate pin counts, addresses, timing values, or register offsets.
4. For register bit fields, preserve exact bit positions. For instructions, preserve exact mnemonics.

---

## Neovim Plugin

### Keymaps (default)

| Key | Action |
|---|---|
| `<leader>dq` | Open query floating window |
| `<leader>di` | Ingest a PDF file (file picker → sends to backend) |
| `<leader>dl` | List ingested documents |

### Floating window layout

```
┌────────────────────────────────────────┐
│ Query                                  │  3 lines, input popup
├────────────────────────────────────────┤
│                                        │
│  Answer streams here (markdown)        │  65% of height
│                                        │
├────────────────────────────────────────┤
│ Sources                                │
│ [1] stm32f4.pdf  p.247  §23.6.3 ADC   │  remainder
│ [2] stm32f4.pdf  p.103  §12.2 Clocks  │
│  <Enter> opens PDF at that page        │
└────────────────────────────────────────┘
```

- Answer buffer: `filetype=markdown` → render-markdown.nvim applies automatically
- Sources: `<Enter>` on a line opens the PDF at that exact page
- `q` or `<Esc>` closes everything

### SSE streaming implementation

Uses `vim.fn.jobstart` + `curl --no-buffer -N` (NOT plenary.curl).
Reason: plenary.curl buffers by newline and doesn't deliver tokens as they arrive.
All buffer writes are inside `vim.schedule()` calls (required — jobstart callbacks are off main thread).

### PDF viewer dispatch order

1. `evince --page-label={page} '{filepath}' &`
2. `zathura --page {page-1} '{filepath}' &`  ← zathura uses 0-indexed pages
3. `xdg-open '{filepath}' &`  ← opens at page 1 (no page targeting)
4. Text fallback: new split buffer showing chunk text + section + page number

---

## Ingest Performance (500+ page PDFs)

- Embeddings run concurrently: `asyncio.gather` with `Semaphore(4)` to cap Ollama load
- ChromaDB writes in batches of 1000 via `collection.upsert()`
- Re-ingest: delete all chunks for `doc_id`, then re-chunk + re-embed
- Skip already-ingested: check if `doc_id` exists first (unless `force=true`)
- PyMuPDF processes pages one at a time — peak memory stays manageable for large PDFs

---

## File Structure

```
DocSense/
├── ARCHITECTURE.md                  ← this file
├── docker-compose.yml               # ChromaDB server
├── .env.example                     # CHROMA_HOST, OLLAMA_HOST, GEN_MODEL, EMBED_MODEL
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                  # FastAPI app + CORS + lifespan
│   │   ├── config.py                # pydantic-settings
│   │   ├── api/
│   │   │   ├── health.py
│   │   │   ├── ingest.py
│   │   │   └── query.py
│   │   ├── core/
│   │   │   ├── chunker.py           # hardware-doc chunker (most complex)
│   │   │   ├── embedder.py          # Ollama nomic-embed-text
│   │   │   ├── retriever.py         # ChromaDB HttpClient
│   │   │   └── generator.py         # Claude API streaming (anthropic SDK)
│   │   └── models/
│   │       └── schemas.py
│   ├── scripts/
│   │   └── ingest_dir.py            # batch ingest CLI
│   └── tests/
│       ├── test_chunker.py
│       └── test_query.py
└── nvim-plugin/
    ├── docsense.lua                 # lazy.nvim plugin spec
    └── lua/docsense/
        ├── init.lua                 # setup(), keymaps
        ├── config.lua               # defaults + user merge
        ├── ui.lua                   # nui.nvim 3-pane layout
        ├── stream.lua               # jobstart SSE consumer
        ├── ingest.lua               # async ingest + notify
        └── pdfopen.lua              # PDF viewer dispatch
```

---

## Python Dependencies

```
fastapi>=0.111.0
uvicorn[standard]>=0.29.0
chromadb>=0.5.0          # HttpClient (server mode)
ollama>=0.2.0            # embeddings only (nomic-embed-text)
anthropic>=0.30.0        # Claude API for generation
pymupdf>=1.24.0          # find_tables() requires >=1.23
pydantic-settings>=2.0.0
tiktoken>=0.7.0          # token counting
httpx>=0.27.0
```

Required env vars:
```
ANTHROPIC_API_KEY=sk-ant-...
OLLAMA_HOST=http://localhost:11434
CHROMA_HOST=localhost
CHROMA_PORT=8001
CLAUDE_MODEL=claude-sonnet-4-6
EMBED_MODEL=nomic-embed-text
```

---

## Open Questions / Things to Decide

- [x] Generation: Claude API `claude-sonnet-4-6` ✓
- [x] Embeddings: Ollama `nomic-embed-text` (local, one-time per PDF) ✓
- [ ] Chunk size: 512-token window is a reasonable default — increase to 1024 for very dense docs?
- [ ] Number of retrieved chunks per query (`n_results`): default 6 — enough context?
- [ ] Should the Neovim plugin also support visual-selection context (append selected code to query)?
- [ ] Backend port: 8000 (default) — any conflict with existing services?
- [ ] ChromaDB port: 8001 — any conflict?
- [ ] Production auth: API key in header? Basic auth? (for shared server deployment)
