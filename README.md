# DocSense

Local RAG system for hardware datasheets, exposed as an MCP server for Claude Code. Ingest MCU datasheets, ISA specs, and application notes once — Claude Code can search them in any project.

---

## Prerequisites

| Tool | Purpose | Install |
|---|---|---|
| Docker | ChromaDB vector store | [docker.com](https://docker.com) |
| Ollama | Local embeddings (CPU, no GPU needed) | `sudo pacman -S ollama` |
| Claude Code | MCP client | already installed |

---

## Setup

### 1. Pull the embedding model

```bash
ollama pull nomic-embed-text
```

### 2. Configure environment

```bash
cp .env.example backend/.env
# Edit backend/.env if your ports differ from defaults
```

### 3. Start ChromaDB

```bash
docker compose up -d
```

ChromaDB persists vector data to `./chroma_data/`.

### 4. Install Python dependencies

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 5. Register the MCP server globally

The MCP config is already written to `~/.claude/mcp.json` — Claude Code picks it up in every project automatically. No per-project setup needed.

If you move the repo, update the paths in `~/.claude/mcp.json`.

---

## Usage

With ChromaDB and Ollama running, Claude Code has access to three tools:

| Tool | What it does |
|---|---|
| `search_hardware_docs` | Semantic search — returns numbered chunks you can cite |
| `list_ingested_docs` | Shows all indexed documents with doc_ids and chunk counts |
| `ingest_pdf` | Runs the full chunk → embed → store pipeline on a PDF |

Just ask naturally — Claude Code decides when to reach for the tools:

```
"What are the SPI clock prescaler options for the STM32F4?"
"Ingest /home/user/datasheets/rp2040_datasheet.pdf"
"Which docs do you have indexed?"
```

### Ingest from command line

For bulk ingestion of many PDFs, ask Claude Code to call `ingest_pdf` in a loop,
or write a small shell loop yourself:

```bash
for f in /path/to/datasheets/*.pdf; do
  claude -p "Use docsense to ingest $f" --no-interactive
done
```

---

## Chunking strategy

Hardware docs need special treatment — register maps and lookup tables must not be split mid-row.

| Chunk type | Method | Token limit |
|---|---|---|
| `prose` | 512-token sliding window, 64-token overlap | 800 |
| `register_table` | Whole table atomic (row-boundary splits only) | 800 |
| `section_summary` | Heading + first paragraph as one chunk | 800 |

Heading hierarchy is detected from PyMuPDF font-size analysis — no LLM needed at ingest time. Token counting uses nomic-embed-text's own tokenizer (`nomic-ai/nomic-embed-text-v1.5`) to avoid context-length mismatches at query time.

Per-chunk metadata stored in ChromaDB:

```python
{
    "doc_id":      str,   # filename slug — used to filter searches to one doc
    "filename":    str,
    "filepath":    str,   # absolute path of the source PDF
    "page":        int,   # 1-indexed page number
    "section":     str,   # "Ch > Sec > Subsec" from heading stack
    "chunk_type":  str,   # prose | register_table | section_summary
    "chunk_index": int,
    "token_count": int,
}
```

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│                  Claude Code                    │
│          (any repo, any project)                │
└────────────────────┬────────────────────────────┘
                     │ MCP stdio (JSON-RPC)
                     ▼
┌─────────────────────────────────────────────────┐
│           backend/mcp_server.py                 │
│                                                 │
│  search_hardware_docs(query, n_results, doc_id) │
│  list_ingested_docs()                           │
│  ingest_pdf(filepath, doc_id, force)            │
└──────┬──────────────┬──────────────┬────────────┘
       │              │              │
       ▼              ▼              ▼
  chunker.py     embedder.py    retriever.py
  (PyMuPDF)      (Ollama        (ChromaDB
  PDF → chunks   nomic-embed)   HttpClient)
                      │              │
                      ▼              ▼
               ┌──────────┐  ┌──────────────┐
               │  Ollama  │  │   ChromaDB   │
               │  :11434  │  │   :8001      │
               │  (local) │  │  (Docker)    │
               └──────────┘  └──────────────┘
```

**Query flow:**
1. Claude Code calls `search_hardware_docs(query)`
2. MCP server embeds the query via Ollama → 384-dim vector
3. ChromaDB returns top-k chunks (cosine similarity)
4. MCP server formats chunks as a numbered citation block
5. Claude Code reads the chunks and synthesises the answer

**Ingest flow:**
1. Claude Code calls `ingest_pdf(filepath)`
2. PyMuPDF extracts text; chunker splits into typed chunks with metadata
3. Ollama embeds each chunk concurrently (4 workers, progress logged to stderr)
4. Embeddings + metadata upserted into ChromaDB in batches of 1000

**Key design choices:**
- Claude Code is the LLM — the MCP server only retrieves, never generates
- Embeddings run fully locally on CPU (Ollama + nomic-embed-text, 274 MB)
- One ChromaDB collection (`docsense_chunks`) with `doc_id` metadata filtering for per-document search
- MCP server registered globally in `~/.claude/mcp.json` — available in every project
