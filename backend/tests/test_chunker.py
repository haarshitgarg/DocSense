"""
Basic chunker tests — run with: pytest backend/tests/test_chunker.py

Requires a real PDF. Set DOCSENSE_TEST_PDF env var to a local PDF path,
or drop any PDF at backend/tests/fixtures/test.pdf.
"""

import os
from pathlib import Path

import pytest

from app.core.chunker import HardwareDocChunker, _slug

FIXTURE_PDF = Path(__file__).parent / "fixtures" / "test.pdf"
TEST_PDF = os.environ.get("DOCSENSE_TEST_PDF", str(FIXTURE_PDF))


def _skip_if_no_pdf():
    return pytest.mark.skipif(
        not Path(TEST_PDF).exists(),
        reason=f"No test PDF at {TEST_PDF}. Set DOCSENSE_TEST_PDF or add backend/tests/fixtures/test.pdf",
    )


@_skip_if_no_pdf()
def test_chunks_are_produced():
    chunker = HardwareDocChunker()
    chunks = chunker.chunk_pdf(TEST_PDF, "test_doc")
    assert len(chunks) > 0, "Expected at least one chunk"


@_skip_if_no_pdf()
def test_chunks_have_required_metadata():
    chunker = HardwareDocChunker()
    chunks = chunker.chunk_pdf(TEST_PDF, "test_doc")
    for c in chunks:
        assert "doc_id" in c.metadata
        assert "filename" in c.metadata
        assert "filepath" in c.metadata
        assert "page" in c.metadata
        assert c.metadata["page"] >= 1
        assert "section" in c.metadata
        assert "chunk_type" in c.metadata
        assert c.metadata["chunk_type"] in ("prose", "register_table", "instruction_row", "section_summary")
        assert "chunk_index" in c.metadata
        assert "token_count" in c.metadata


@_skip_if_no_pdf()
def test_chunks_within_token_limit():
    from app.core.chunker import MAX_TOKENS
    chunker = HardwareDocChunker()
    chunks = chunker.chunk_pdf(TEST_PDF, "test_doc")
    oversized = [c for c in chunks if c.token_count > MAX_TOKENS]
    assert len(oversized) == 0, f"{len(oversized)} chunks exceed {MAX_TOKENS} tokens"


@_skip_if_no_pdf()
def test_chunks_have_nonempty_text():
    chunker = HardwareDocChunker()
    chunks = chunker.chunk_pdf(TEST_PDF, "test_doc")
    empty = [c for c in chunks if not c.text.strip()]
    assert len(empty) == 0, f"{len(empty)} chunks have empty text"


@_skip_if_no_pdf()
def test_chunk_indices_are_sequential():
    chunker = HardwareDocChunker()
    chunks = chunker.chunk_pdf(TEST_PDF, "test_doc")
    indices = [c.metadata["chunk_index"] for c in chunks]
    assert indices == list(range(len(chunks)))


def test_slug():
    assert _slug("STM32F4xx_Reference_Manual.pdf") == "stm32f4xx_reference_manual"
    assert _slug("esp32 datasheet.pdf") == "esp32_datasheet"
    assert _slug("RP2040.pdf") == "rp2040"
