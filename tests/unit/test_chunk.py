import hashlib

import pytest

from patentpath.ingest.chunk import (
    Block,
    Piece,
    chunk_fixed,
    chunk_pages,
    chunk_structure,
    merge_tiny,
    split_long,
    split_rows,
    tokens,
)


def page(text, number=1, headings=None):
    return (number, text, headings or [])


def test_tokens_minimum_is_one():
    assert tokens("") == 1


def test_tokens_estimate_four_characters():
    assert tokens("12345678") == 2


def test_piece_sha256_is_correct():
    piece = Piece("hello", "text", 0, 1, 1)
    assert piece.sha256 == hashlib.sha256(b"hello").hexdigest()


def test_fixed_chunk_empty_pages():
    assert chunk_fixed([]) == []


def test_fixed_chunk_empty_text():
    assert chunk_fixed([page("   ")]) == []


def test_fixed_chunks_respect_size():
    text = " ".join(["word"] * 100)
    chunks = chunk_fixed([page(text)], max_tokens=10, overlap=2)
    assert chunks
    assert all(piece.tokens <= 10 for piece in chunks)


def test_fixed_chunks_have_overlap():
    text = " ".join(f"word{i}" for i in range(80))
    chunks = chunk_fixed([page(text)], max_tokens=10, overlap=2)
    assert len(chunks) > 1
    assert any(
        set(chunks[i].text.split()) & set(chunks[i + 1].text.split())
        for i in range(len(chunks) - 1)
    )


def test_fixed_chunk_tracks_page_numbers():
    pages = [page("alpha " * 30, 1), page("beta " * 30, 2)]
    chunks = chunk_fixed(pages, max_tokens=10, overlap=1)
    assert any(piece.page_no == 1 for piece in chunks)
    assert any(piece.page_end == 2 for piece in chunks)


def test_fixed_rejects_invalid_size():
    with pytest.raises(ValueError):
        chunk_fixed([page("text")], max_tokens=0)


def test_fixed_rejects_overlap_at_size():
    with pytest.raises(ValueError):
        chunk_fixed([page("text")], max_tokens=10, overlap=10)


def test_unknown_strategy_raises():
    with pytest.raises(ValueError):
        chunk_pages([page("text")], strategy="unknown")


def test_structure_empty_pages():
    assert chunk_structure([]) == []


def test_structure_tracks_heading_path():
    text = "# Introduction\n\nThis is the introduction text."
    pieces = chunk_structure([page(text)], max_tokens=100)
    children = [piece for piece in pieces if piece.kind != "parent"]
    assert children
    assert children[0].headings == ["Introduction"]


def test_structure_preserves_small_table():
    table = "| Name | Value |\n|---|---|\n| A | 1 |\n| B | 2 |"
    pieces = chunk_structure([page(table)], max_tokens=100)
    children = [piece for piece in pieces if piece.kind != "parent"]
    assert any(piece.kind == "table" for piece in children)
    assert any("| A | 1 |" in piece.text for piece in children)


def test_split_rows_repeats_table_header():
    table = "| Name | Value |\n|---|---|\n" + "\n".join(
        f"| Row{i} | {'value' * 5} |" for i in range(20)
    )
    block = Block(table, "table", 1, [])
    parts = split_rows(block, max_tokens=15)
    assert len(parts) > 1
    assert all("| Name | Value |" in part.text for part in parts)


def test_split_long_paragraph():
    text = " ".join(["This is a sentence with several words."] * 20)
    block = Block(text, "text", 1, ["Section"])
    parts = split_long(block, max_tokens=10)
    assert len(parts) > 1
    assert all(part.headings == ["Section"] for part in parts)


def test_structure_children_have_parent_ids():
    text = " ".join(["This is a paragraph with several words."] * 20)
    pieces = chunk_structure([page(text)], max_tokens=20)
    parents = [piece for piece in pieces if piece.kind == "parent"]
    children = [piece for piece in pieces if piece.kind != "parent"]
    assert parents
    assert children
    assert all(child.parent_id is not None for child in children)
    assert all(child.parent_id == parents[0].ordinal for child in children)


def test_merge_tiny_units():
    first = [Block("a " * 20, "text", 1, [])]
    second = [Block("b " * 20, "text", 1, [])]
    merged = merge_tiny([first, second], max_tokens=40)
    assert len(merged) == 1
    assert len(merged[0]) == 2
