#!/usr/bin/env python3
"""Batch ingest all PDFs in a directory, showing live SSE progress."""

import argparse
import json
import sys
from pathlib import Path

import httpx


def ingest_file(pdf: Path, base_url: str, force: bool) -> bool:
    """Ingest a single PDF, streaming progress to stdout. Returns True on success."""
    print(f"\n  {pdf.name}")
    payload = {"filepath": str(pdf.resolve()), "force": force}

    try:
        with httpx.stream(
            "POST",
            f"{base_url}/ingest",
            json=payload,
            timeout=None,  # no timeout — SSE keeps the connection alive
            headers={"Accept": "text/event-stream"},
        ) as resp:
            resp.raise_for_status()

            pending_event = None
            for line in resp.iter_lines():
                line = line.strip()

                if line.startswith("event: "):
                    pending_event = line[7:]
                elif line.startswith("data: "):
                    raw = line[6:]
                    try:
                        data = json.loads(raw)
                    except json.JSONDecodeError:
                        continue

                    if pending_event == "progress":
                        stage = data.get("stage", "")
                        msg = data.get("message", "")
                        if stage == "embedding" and "pct" in data:
                            # Overwrite the same line for embedding progress
                            print(
                                f"\r    [{stage}] {data['done']}/{data['total']} "
                                f"({data['pct']}%)    ",
                                end="",
                                flush=True,
                            )
                        else:
                            print(f"\r    [{stage}] {msg}          ")
                    elif pending_event == "done":
                        print(f"\r    ✓ {data['chunk_count']} chunks ingested          ")
                        return True
                    elif pending_event == "error":
                        print(f"\r    ✗ {data.get('detail', 'unknown error')}")
                        return False

                    pending_event = None

    except httpx.HTTPStatusError as e:
        print(f"    ✗ HTTP {e.response.status_code}: {e.response.text[:200]}")
        return False
    except Exception as e:
        print(f"    ✗ {e}")
        return False

    return False


def ingest_all(directory: str, base_url: str = "http://localhost:8000", force: bool = False):
    pdfs = list(Path(directory).rglob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found in {directory}")
        sys.exit(0)

    print(f"Found {len(pdfs)} PDFs in {directory}")
    ok = sum(ingest_file(pdf, base_url, force) for pdf in pdfs)
    print(f"\nDone: {ok}/{len(pdfs)} ingested successfully")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch ingest PDFs into DocSense")
    parser.add_argument("directory", help="Directory to scan for PDFs")
    parser.add_argument("--url", default="http://localhost:8000", help="DocSense backend URL")
    parser.add_argument("--force", action="store_true", help="Re-ingest already-ingested docs")
    args = parser.parse_args()
    ingest_all(args.directory, args.url, args.force)
