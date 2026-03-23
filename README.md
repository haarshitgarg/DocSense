# DocSense

Local RAG system for hardware datasheets integrated into Neovim. Ask questions about MCU datasheets, ISA specs, and application notes while coding — get grounded answers with exact page references.

## How it works

```
PDF → chunk (PyMuPDF) → embed (Ollama nomic-embed-text) → ChromaDB
                                                               ↓
Neovim  ←─── answer + sources ←─── claude CLI ←─── retrieved chunks
```

- **Embeddings**: one-time per PDF, runs locally via Ollama (CPU)
- **Generation**: `claude` CLI subprocess — no API key management
- **Vector store**: ChromaDB in Docker server mode (shared, multi-user ready)
- **Neovim UI**: 3-pane floating window — query / answer / sources

---

## Prerequisites

| Tool | Purpose | Install |
|---|---|---|
| Docker | ChromaDB server | [docker.com](https://docker.com) |
| Ollama | Local embeddings | `sudo pacman -S ollama` |
| Claude Code CLI | Generation (`claude` command) | already installed |
| Python 3.11+ | Backend | system |

---

## Setup

### 1. Pull the embedding model

```bash
ollama pull nomic-embed-text
```

### 2. Configure environment

```bash
cd ~/Documents/vibecoding/DocSense
cp .env.example backend/.env
# Edit backend/.env if your ports differ from defaults
```

### 3. Start services

**Option A — convenience script (recommended for dev):**
```bash
./start.sh
```

**Option B — systemd user service (auto-start on login):**
```bash
# First run start.sh once so Docker pulls the ChromaDB image
./start.sh --once

# Then install the systemd service
cp systemd/docsense-backend.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now docsense-backend
```

**Option C — manual:**
```bash
docker compose up -d
cd backend && source .venv/bin/activate
uvicorn app.main:app --port 8000 --reload
```

### 4. Verify

```bash
curl http://localhost:8000/health
# {"status":"ok","chroma":"ok","ollama":"ok"}
```

### 5. Register the Neovim plugin

```bash
ln -s ~/Documents/vibecoding/DocSense/nvim-plugin/docsense.lua \
      ~/.config/nvim/lua/plugins/docsense.lua
```

Then in Neovim: `:Lazy sync`

---

## Ingest PDFs

```bash
# Ingest a whole directory (shows live progress)
python backend/scripts/ingest_dir.py /path/to/datasheets/

# Or from Neovim: <leader>di → enter PDF path → Enter
```

Progress is streamed live — no silent waiting, no timeouts.

---

## Neovim Usage

| Key | Action |
|---|---|
| `<leader>dq` | Open query window |
| `<leader>dq` (visual) | Open query with selected code as context |
| `<leader>di` | Ingest a PDF |
| `<leader>dl` | List ingested documents |

**In the query window:**

| Key | Action |
|---|---|
| `<Enter>` | Submit query |
| `q` / `<Esc>` | Close |
| `<Enter>` on a source line | Open PDF at that exact page |

---

## Query window layout

```
┌────────────────────────────────────────┐
│           DocSense — Query             │
├────────────────────────────────────────┤
│                                        │
│  Answer renders here (markdown)        │
│                                        │
├────────────────────────────────────────┤
│ Sources                                │
│ [1] stm32f4.pdf  p.247  §23.6 ADC     │
│ [2] stm32f4.pdf  p.103  §12.2 Clocks  │
│  <Enter> to open PDF at page           │
└────────────────────────────────────────┘
```

PDF viewer dispatch order: `evince --page-label` → `zathura` → `xdg-open` → text buffer fallback.

---

## Project structure

```
DocSense/
├── start.sh                         # start ChromaDB + backend together
├── docker-compose.yml               # ChromaDB server (port 8001)
├── .env.example                     # environment variable reference
├── systemd/
│   └── docsense-backend.service     # systemd user service
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app
│   │   ├── config.py                # settings from .env
│   │   ├── api/
│   │   │   ├── health.py            # GET /health
│   │   │   ├── ingest.py            # POST /ingest (SSE progress stream)
│   │   │   └── query.py             # POST /query
│   │   └── core/
│   │       ├── chunker.py           # hardware-doc PDF chunker
│   │       ├── embedder.py          # Ollama nomic-embed-text
│   │       ├── retriever.py         # ChromaDB client
│   │       └── generator.py        # claude CLI subprocess
│   └── scripts/
│       └── ingest_dir.py            # batch ingest CLI
└── nvim-plugin/
    ├── docsense.lua                 # lazy.nvim plugin spec
    └── lua/docsense/
        ├── init.lua                 # keymaps + commands
        ├── ui.lua                   # floating window
        ├── client.lua               # HTTP client
        ├── ingest.lua               # ingest + progress notifications
        └── pdfopen.lua              # PDF viewer dispatch
```

---

## API reference

```
GET  /health                         → {status, chroma, ollama}
GET  /ingest/documents               → {documents: [...]}
POST /ingest                         → SSE stream (progress → done)
     {filepath, doc_id?, force?}
DELETE /documents/{doc_id}           → {deleted_chunks}
POST /query                          → {answer, sources}
     {query, doc_id?, n_results?, context?}
```

---

## Chunking strategy

Hardware docs get special treatment:

| Chunk type | Method |
|---|---|
| Prose | 512-token sliding window, 64-token overlap |
| Register table | Whole table atomic (never split mid-row) |
| Section heading | Heading + first paragraph as a standalone chunk |

Heading hierarchy is detected from PyMuPDF font sizes — no LLM needed. Token counting uses nomic-embed-text's own tokenizer to avoid context-length mismatches.
