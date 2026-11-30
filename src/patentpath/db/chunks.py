"""All SQL and persistence operations for document chunks."""

import random
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from patentpath.db.models import Chunk, Document, Page
from patentpath.ingest.chunk import Piece

SKIP_KEYS = {"extract", "parser", "pages", "tables", "chars", "summary"}
BUCKETS = (0, 50, 100, 200, 300, 400, 600, 1000)


def chunk_metadata(document: Document) -> dict[str, Any]:
    """Copy useful document metadata into each chunk."""
    metadata = {
        key: value for key, value in (document.metadata_ or {}).items() if key not in SKIP_KEYS
    }
    metadata["doc_type"] = document.doc_type
    return metadata


def percentile(values: list[int], q: float) -> int:
    "The value below which a fraction q of sorted values lies (nearest rank)."
    return values[min(len(values) - 1, int(q * len(values)))] if values else 0


class ChunkRepository:
    """Database operations for document chunks."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def pages(self, document_id: int) -> list[tuple]:
        """Return a document's pages in chunker input format."""
        rows = await self.session.scalars(
            select(Page).where(Page.document_id == document_id).order_by(Page.page_no)
        )
        return [(page.page_no, page.text, page.headings or []) for page in rows]

    async def exists(self, document_id: int, strategy: str) -> bool:
        """Check whether chunks already exist for a document and strategy."""
        count = await self.session.scalar(
            select(func.count(Chunk.id)).where(
                Chunk.document_id == document_id,
                Chunk.strategy == strategy,
            )
        )
        return bool(count)

    async def todo(
        self,
        strategy: str,
        *,
        rebuild: bool = False,
    ) -> list[Document]:
        """Find parsed documents needing chunks, or all parsed docs when rebuilding."""
        stmt = select(Document).where(Document.pages.any())

        if not rebuild:
            done = select(Chunk.document_id).where(Chunk.strategy == strategy)
            stmt = stmt.where(~Document.id.in_(done))

        stmt = stmt.order_by(Document.id)
        rows = await self.session.scalars(stmt)
        return list(rows)

    async def replace(
        self,
        document: Document,
        strategy: str,
        pieces: list[Piece],
    ) -> int:
        """Replace a document's chunks for one strategy."""
        await self.session.execute(
            delete(Chunk).where(
                Chunk.document_id == document.id,
                Chunk.strategy == strategy,
            )
        )

        parents = [piece for piece in pieces if piece.kind == "parent"]
        children = [piece for piece in pieces if piece.kind != "parent"]

        metadata = chunk_metadata(document)
        parent_count = len(parents)

        # Insert all parents in one batch.
        parent_rows = [
            Chunk(
                document_id=document.id,
                parent_id=None,
                strategy=strategy,
                ordinal=parent.ordinal,
                kind=parent.kind,
                page_no=parent.page_no,
                page_end=parent.page_end,
                headings=parent.headings,
                metadata_=metadata,
                tokens=parent.tokens,
                sha256=parent.sha256,
                text=parent.text,
            )
            for parent in parents
        ]

        self.session.add_all(parent_rows)
        await self.session.flush()

        parent_ids = {
            parent.ordinal: row.id for parent, row in zip(parents, parent_rows, strict=True)
        }

        # Insert all children in one batch.
        child_rows = [
            Chunk(
                document_id=document.id,
                parent_id=(
                    parent_ids.get(child.parent_id) if child.parent_id is not None else None
                ),
                strategy=strategy,
                ordinal=parent_count + child.ordinal,
                kind=child.kind,
                page_no=child.page_no,
                page_end=child.page_end,
                headings=child.headings,
                metadata_=metadata,
                tokens=child.tokens,
                sha256=child.sha256,
                text=child.text,
            )
            for child in children
        ]

        self.session.add_all(child_rows)
        await self.session.flush()

        return len(pieces)

    async def refresh_metadata(self, document_id: int | None = None) -> int:
        """Refresh copied metadata for existing chunks."""
        stmt = select(Chunk, Document).join(Document, Chunk.document_id == Document.id)

        if document_id is not None:
            stmt = stmt.where(Chunk.document_id == document_id)

        rows = (await self.session.execute(stmt)).all()

        for chunk, document in rows:
            chunk.metadata_ = chunk_metadata(document)

        await self.session.flush()
        return len(rows)

    async def stats(self, strategy: str, limit_tokens: int) -> dict[str, Any]:
        """Numbers describing one strategy's chunks; parent sizes are counted apart."""
        rows = (
            await self.session.execute(
                select(Chunk.kind, Chunk.tokens, Chunk.sha256).where(Chunk.strategy == strategy)
            )
        ).all()

        sizes = sorted(tokens for kind, tokens, _ in rows if kind != "parent")
        hashes = [sha for kind, _, sha in rows if kind != "parent"]

        kinds: dict[str, int] = {}
        for kind, _, _ in rows:
            kinds[kind] = kinds.get(kind, 0) + 1

        edges = [*BUCKETS, 10**9]
        histogram = [
            sum(low <= size < high for size in sizes)
            for low, high in zip(edges, edges[1:], strict=False)
        ]

        documents = await self.session.scalar(
            select(func.count(func.distinct(Chunk.document_id))).where(Chunk.strategy == strategy)
        )

        biggest = (
            await self.session.execute(
                select(Document.title, func.count())
                .join(Chunk, Chunk.document_id == Document.id)
                .where(Chunk.strategy == strategy, Chunk.kind != "parent")
                .group_by(Document.id)
                .order_by(func.count().desc())
                .limit(1)
            )
        ).first()

        return {
            "strategy": strategy,
            "documents": documents or 0,
            "biggest": (
                f"{biggest[0][:40]} ({biggest[1] * 100 / len(sizes):.1f}%)"
                if biggest and sizes
                else ""
            ),
            "chunks": len(sizes),
            "parents": kinds.pop("parent", 0),
            "kinds": kinds,
            "tokens": sum(sizes),
            "min": sizes[0] if sizes else 0,
            "p10": percentile(sizes, 0.10),
            "median": percentile(sizes, 0.50),
            "p90": percentile(sizes, 0.90),
            "max": sizes[-1] if sizes else 0,
            "tiny": sum(size < 20 for size in sizes),
            "over": sum(size > limit_tokens for size in sizes),
            "duplicates": len(hashes) - len(set(hashes)),
            "histogram": histogram,
        }

    async def sample(
        self,
        strategy: str,
        count: int,
        seed: int,
    ) -> list[dict[str, Any]]:
        """Pick a reproducible random sample of non-parent chunks."""
        ids = list(
            await self.session.scalars(
                select(Chunk.id)
                .where(Chunk.strategy == strategy, Chunk.kind != "parent")
                .order_by(Chunk.id)
            )
        )
        chosen = random.Random(seed).sample(ids, min(count, len(ids)))
        rows = await self.session.execute(
            select(Chunk, Document.title)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.id.in_(chosen))
            .order_by(Chunk.id)
        )
        return [
            {
                "id": chunk.id,
                "document": title,
                "page": chunk.page_no,
                "headings": chunk.headings,
                "kind": chunk.kind,
                "tokens": chunk.tokens,
                "text": chunk.text,
            }
            for chunk, title in rows
        ]
