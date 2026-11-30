"""Pure-Python document chunking strategies."""

import bisect
import hashlib
import re
from dataclasses import dataclass, field

from patentpath.ingest.parse import FENCE, HEADING, heading_title

CHARS = 4
PARENT_TOKENS = 1200
MIN_TOKENS = 40

BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")


def tokens(text: str) -> int:
    """Estimate token count using approximately four characters per token."""
    return max(1, len(text) // CHARS)


@dataclass
class Block:
    """A document block that should normally remain intact."""

    text: str
    kind: str = "text"
    page_no: int = 1
    headings: list[str] = field(default_factory=list)


@dataclass
class Piece:
    """A chunk produced by a chunking strategy."""

    text: str
    kind: str
    ordinal: int
    page_no: int
    page_end: int
    headings: list[str] = field(default_factory=list)
    parent_id: int | None = None

    @property
    def tokens(self) -> int:
        return tokens(self.text)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


def heading_marks(pages: list[tuple]) -> tuple[str, list[int], list[list[str]]]:
    """Join pages and track page starts and heading paths."""
    parts: list[str] = []
    page_starts: list[int] = []
    marks: list[int] = [0]
    paths: list[list[str]] = [list(pages[0][2]) if pages else []]

    offset = 0
    current_path = list(pages[0][2]) if pages else []

    for _page_no, text, start_path in pages:
        page_starts.append(offset)
        parts.append(text)
        offset += len(text) + 2

        if list(start_path) != current_path:
            current_path = list(start_path)
            marks.append(offset)
            paths.append(current_path)

    return "\n\n".join(parts), page_starts, paths


def _page_at(offset: int, page_starts: list[int], pages: list[tuple]) -> int:
    """Return the page number containing a text offset."""
    if not pages:
        return 1

    index = bisect.bisect_right(page_starts, offset) - 1
    index = max(0, min(index, len(pages) - 1))
    return pages[index][0]


def _path_at(offset: int, marks: list[int], paths: list[list[str]]) -> list[str]:
    """Return the heading path active at a text offset."""
    if not paths:
        return []

    index = bisect.bisect_right(marks, offset) - 1
    index = max(0, min(index, len(paths) - 1))
    return list(paths[index])


def chunk_fixed(
    pages: list[tuple],
    max_tokens: int = 400,
    overlap: int = 60,
) -> list[Piece]:
    """Split joined page text into fixed-size overlapping chunks."""
    if max_tokens < 1:
        raise ValueError("max_tokens must be at least 1")
    if overlap < 0:
        raise ValueError("overlap cannot be negative")
    if overlap >= max_tokens:
        raise ValueError("overlap must be smaller than max_tokens")
    if not pages:
        return []

    text, page_starts, paths = heading_marks(pages)
    if not text.strip():
        return []

    marks = [0]
    current_path = list(pages[0][2]) if pages else []
    offset = 0
    for _, page_text, start_path in pages:
        if list(start_path) != current_path:
            current_path = list(start_path)
            marks.append(offset)
        offset += len(page_text) + 2

    size = max_tokens * CHARS
    pieces: list[Piece] = []
    start = 0

    while start < len(text):
        end = min(start + size, len(text))

        if end < len(text):
            boundary = text.rfind(" ", start, end)
            if boundary > start:
                end = boundary

        chunk_text = text[start:end].strip()
        if chunk_text:
            pieces.append(
                Piece(
                    text=chunk_text,
                    kind="text",
                    ordinal=len(pieces),
                    page_no=_page_at(start, page_starts, pages),
                    page_end=_page_at(max(start, end - 1), page_starts, pages),
                    headings=_path_at(start, marks, paths),
                )
            )

        if end >= len(text):
            break

        start = max(start + 1, end - overlap * CHARS)

    return pieces


def split_blocks(pages: list[tuple]) -> list[Block]:
    """Split page text into headings, paragraphs, lists, tables and code."""
    blocks: list[Block] = []
    in_code = False

    for page_no, text, headings in pages:
        lines = text.splitlines()
        current: list[str] = []
        current_kind = "text"

        def flush(
            current: list[str],
            kind: str,
            page: int,
            path: list[str],
        ) -> list[str]:
            value = "\n".join(current).strip()
            if value:
                blocks.append(
                    Block(
                        text=value,
                        kind=kind,
                        page_no=page,
                        headings=list(path),
                    )
                )
            return []

        for line in lines:
            if FENCE.match(line):
                if not in_code:
                    current = flush(current, current_kind, page_no, headings)
                    current_kind = "code"
                    current.append(line)
                    in_code = True
                else:
                    current.append(line)
                    current = flush(current, current_kind, page_no, headings)
                    current_kind = "text"
                    in_code = False
                continue

            if in_code:
                current.append(line)
                continue

            heading = HEADING.match(line)
            if heading:
                current = flush(current, current_kind, page_no, headings)
                blocks.append(
                    Block(
                        text=line.strip(),
                        kind="heading",
                        page_no=page_no,
                        headings=list(headings),
                    )
                )
                continue

            if TABLE_ROW.match(line):
                if current_kind != "table":
                    current = flush(current, current_kind, page_no, headings)
                    current_kind = "table"
                current.append(line)
                continue

            if current_kind == "table":
                current = flush(current, current_kind, page_no, headings)
                current_kind = "text"

            if not line.strip():
                current = flush(current, current_kind, page_no, headings)
                current_kind = "text"
                continue

            if BULLET.match(line):
                if current_kind != "list":
                    current = flush(current, current_kind, page_no, headings)
                    current_kind = "list"
                current.append(line)
                continue

            if current_kind == "list":
                current.append(line)
            else:
                current_kind = "text"
                current.append(line)

        current = flush(current, current_kind, page_no, headings)

    return blocks


def to_blocks(pages: list[tuple]) -> list[Block]:
    """Attach heading blocks to the heading path of following content."""
    blocks = split_blocks(pages)
    result: list[Block] = []
    path: list[str] = []

    for block in blocks:
        if block.kind == "heading":
            match = HEADING.match(block.text)
            if match:
                level = len(match.group(1))
                title = heading_title(match.group(2))
                path = path[: level - 1]
                path.append(title)
            continue

        block.headings = list(path) or list(block.headings)
        result.append(block)

    return result


def split_long(block: Block, max_tokens: int) -> list[Block]:
    """Split a long paragraph by sentences, then by character windows."""
    if tokens(block.text) <= max_tokens:
        return [block]

    sentences = re.split(r"(?<=[.!?])\s+", block.text.strip())
    result: list[Block] = []
    current: list[str] = []

    for sentence in sentences:
        candidate = " ".join(current + [sentence]).strip()
        if current and tokens(candidate) > max_tokens:
            result.append(
                Block(
                    text=" ".join(current),
                    kind=block.kind,
                    page_no=block.page_no,
                    headings=list(block.headings),
                )
            )
            current = [sentence]
        else:
            current.append(sentence)

    if current:
        result.append(
            Block(
                text=" ".join(current),
                kind=block.kind,
                page_no=block.page_no,
                headings=list(block.headings),
            )
        )

    final: list[Block] = []
    for item in result:
        if tokens(item.text) <= max_tokens:
            final.append(item)
            continue

        width = max_tokens * CHARS
        text = item.text
        start = 0

        while start < len(text):
            end = min(start + width, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start, end)
                if boundary > start:
                    end = boundary

            value = text[start:end].strip()
            if value:
                final.append(
                    Block(
                        text=value,
                        kind=item.kind,
                        page_no=item.page_no,
                        headings=list(item.headings),
                    )
                )
            start = end

    return final


def split_rows(block: Block, max_tokens: int) -> list[Block]:
    """Split oversized tables or code blocks at row/line boundaries."""
    lines = block.text.splitlines()
    if not lines:
        return [block]

    header: list[str] = []
    if block.kind == "table" and len(lines) >= 2 and TABLE_SEPARATOR.match(lines[1]):
        header = lines[:2]
        lines = lines[2:]

    result: list[Block] = []
    current = list(header)

    for line in lines:
        candidate = "\n".join(current + [line])
        if current and tokens(candidate) > max_tokens:
            if len(current) > len(header):
                result.append(
                    Block(
                        text="\n".join(current),
                        kind=block.kind,
                        page_no=block.page_no,
                        headings=list(block.headings),
                    )
                )
            current = list(header)

        current.append(line)

    if current and (len(current) > len(header) or not result):
        result.append(
            Block(
                text="\n".join(current),
                kind=block.kind,
                page_no=block.page_no,
                headings=list(block.headings),
            )
        )

    return result or [block]


def section_units(blocks: list[Block], max_tokens: int) -> list[list[Block]]:
    """Pack blocks into section units without splitting normal blocks."""
    units: list[list[Block]] = []
    current: list[Block] = []
    current_tokens = 0

    for block in blocks:
        block_tokens = tokens(block.text)

        if block.kind in {"table", "code"} and block_tokens > max_tokens * 3:
            if current:
                units.append(current)
                current = []
                current_tokens = 0
            units.extend([[part] for part in split_rows(block, max_tokens)])
            continue

        if block_tokens > max_tokens:
            if current:
                units.append(current)
                current = []
                current_tokens = 0
            units.extend([[part] for part in split_long(block, max_tokens)])
            continue

        if current and current_tokens + block_tokens > max_tokens:
            units.append(current)
            current = []
            current_tokens = 0

        current.append(block)
        current_tokens += block_tokens

    if current:
        units.append(current)

    return units


def merge_tiny(units: list[list[Block]], max_tokens: int) -> list[list[Block]]:
    """Merge tiny adjacent units when their combined size remains reasonable."""
    merged: list[list[Block]] = []

    for unit in units:
        unit_tokens = sum(tokens(block.text) for block in unit)

        if merged:
            previous = merged[-1]
            previous_tokens = sum(tokens(block.text) for block in previous)

            if (
                unit_tokens < MIN_TOKENS or previous_tokens < MIN_TOKENS
            ) and previous_tokens + unit_tokens <= max_tokens * 5 // 4:
                merged[-1] = previous + unit
                continue

        merged.append(unit)

    return merged


def chunk_structure(
    pages: list[tuple],
    max_tokens: int = 400,
    overlap: int = 60,
) -> list[Piece]:
    """Chunk by document structure, preserving blocks where possible."""
    if max_tokens < 1:
        raise ValueError("max_tokens must be at least 1")
    if not pages:
        return []

    blocks = to_blocks(pages)
    if not blocks:
        return []

    units = section_units(blocks, max_tokens)
    units = merge_tiny(units, max_tokens)

    pieces: list[Piece] = []

    for unit in units:
        text = "\n\n".join(block.text for block in unit).strip()
        if not text:
            continue

        page_numbers = [block.page_no for block in unit]
        headings = list(unit[0].headings)

        pieces.append(
            Piece(
                text=text,
                kind=unit[0].kind,
                ordinal=len(pieces),
                page_no=min(page_numbers),
                page_end=max(page_numbers),
                headings=headings,
            )
        )

    # Parent pieces group nearby child pieces for retrieval context.
    parents: list[Piece] = []
    parent_children: list[Piece] = []
    parent_tokens = 0

    def flush_parent(children: list[Piece]) -> None:
        if not children:
            return

        parent = Piece(
            text="\n\n".join(child.text for child in children),
            kind="parent",
            ordinal=len(parents),
            page_no=children[0].page_no,
            page_end=children[-1].page_end,
            headings=list(children[0].headings),
        )
        parents.append(parent)

        # Assign each child to the exact parent group that contains it.
        for child in children:
            child.parent_id = parent.ordinal

    for piece in pieces:
        if parent_children and parent_tokens + piece.tokens > PARENT_TOKENS:
            flush_parent(parent_children)
            parent_children = []
            parent_tokens = 0

        parent_children.append(piece)
        parent_tokens += piece.tokens

    flush_parent(parent_children)

    return parents + pieces


STRATEGIES = {
    "fixed": chunk_fixed,
    "structure": chunk_structure,
}


def chunk_pages(
    pages: list[tuple],
    strategy: str = "structure",
    max_tokens: int = 400,
    overlap: int = 60,
) -> list[Piece]:
    """Chunk pages using the selected strategy."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown chunking strategy: {strategy}")

    return STRATEGIES[strategy](pages, max_tokens, overlap)
