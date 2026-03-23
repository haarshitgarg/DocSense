#!/usr/bin/env python3
"""Batch ingest all PDFs in a directory."""

import argparse
import sys
from pathlib import Path

import httpx


def ingest_all(directory: str, base_url: str = "http://localhost:8000", force: bool = False):
    pdfs = list(Path(directory).rglob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found in {directory}")
        sys.exit(0)

    print(f"Found {len(pdfs)} PDFs")
    ok = 0
    for pdf in pdfs:
        print(f"  Ingesting {pdf.name} ...", end=" ", flush=True)
        try:
            r = httpx.post(
                f"{base_url}/ingest",
                json={"filepath": str(pdf.resolve()), "force": force},
                timeout=600,
            )
            r.raise_for_status()
            data = r.json()
            print(f"{data['chunk_count']} chunks")
            ok += 1
        except Exception as e:
            print(f"FAILED: {e}")

    print(f"\nDone: {ok}/{len(pdfs)} ingested")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch ingest PDFs into DocSense")
    parser.add_argument("directory", help="Directory to scan for PDFs")
    parser.add_argument("--url", default="http://localhost:8000", help="DocSense backend URL")
    parser.add_argument("--force", action="store_true", help="Re-ingest already-ingested docs")
    args = parser.parse_args()
    ingest_all(args.directory, args.url, args.force)
