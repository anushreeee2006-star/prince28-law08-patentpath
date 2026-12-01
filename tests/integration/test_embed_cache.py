"""PostgreSQL integration tests for the embedding cache."""

import hashlib

from sqlalchemy import func, select

from patentpath.db.models import Chunk, Document, EmbeddingCache
from patentpath.ingest.embed import (
    FakeEmbedder,
    cache_counts,
    embed_chunks,
)


async def add_document(session, external_id):
    document = Document(
        external_id=external_id,
        title=f"Test document {external_id}",
        source_url="https://example.com/test",
        licence="CC BY 4.0",
        doc_type="guideline",
        sha256=hashlib.sha256(external_id.encode()).hexdigest(),
        metadata_={},
    )
    session.add(document)
    await session.flush()
    return document


async def add_chunk(
    session,
    document_id,
    text,
    ordinal,
    *,
    kind="text",
):
    session.add(
        Chunk(
            document_id=document_id,
            strategy="fixed",
            ordinal=ordinal,
            kind=kind,
            page_no=1,
            page_end=1,
            headings=[],
            metadata_={},
            tokens=max(1, len(text) // 4),
            sha256=hashlib.sha256(text.encode()).hexdigest(),
            text=text,
        )
    )
    await session.flush()


async def test_second_run_uses_cache_without_embedding_again(db_session_factory):
    async with db_session_factory() as session:
        document = await add_document(session, "cache-test")
        await add_chunk(session, document.id, "Patent application requirements", 0)
        await add_chunk(session, document.id, "Patent examination procedure", 1)

        embedder = FakeEmbedder(model="cache-model", dims=8)

        first = await embed_chunks(session, embedder, "fixed", batch=2)
        assert first["embedded"] == 2
        assert first["batches"] == 1
        assert embedder.calls == 1

        second = await embed_chunks(session, embedder, "fixed", batch=2)
        assert second["embedded"] == 0
        assert second["batches"] == 0
        assert embedder.calls == 1

        counts = await cache_counts(session, embedder, "fixed")
        assert counts == {"texts": 2, "cached": 2, "missing": 0}


async def test_different_models_and_dimensions_get_separate_cache_rows(
    db_session_factory,
):
    async with db_session_factory() as session:
        document = await add_document(session, "model-isolation")
        await add_chunk(session, document.id, "A patent has claims", 0)

        configurations = [
            FakeEmbedder(model="model-a", dims=8),
            FakeEmbedder(model="model-b", dims=8),
            FakeEmbedder(model="model-a", dims=4),
        ]

        for embedder in configurations:
            result = await embed_chunks(session, embedder, "fixed")
            assert result["embedded"] == 1

        total = await session.scalar(select(func.count()).select_from(EmbeddingCache))
        assert total == 3


async def test_limit_document_filter_and_parent_exclusion(db_session_factory):
    async with db_session_factory() as session:
        first = await add_document(session, "filter-first")
        second = await add_document(session, "filter-second")

        await add_chunk(session, first.id, "First document child one", 0)
        await add_chunk(session, first.id, "First document child two", 1)
        await add_chunk(
            session,
            first.id,
            "First document parent section",
            2,
            kind="parent",
        )
        await add_chunk(session, second.id, "Second document child", 0)

        embedder = FakeEmbedder(model="filter-model", dims=8)

        limited = await embed_chunks(
            session,
            embedder,
            "fixed",
            limit=1,
            document_id=first.id,
        )
        assert limited["embedded"] == 1

        remaining = await embed_chunks(
            session,
            embedder,
            "fixed",
            document_id=first.id,
        )
        assert remaining["embedded"] == 1

        other = await embed_chunks(
            session,
            embedder,
            "fixed",
            document_id=second.id,
        )
        assert other["embedded"] == 1

        total = await session.scalar(select(func.count()).select_from(EmbeddingCache))
        assert total == 3

        counts = await cache_counts(session, embedder, "fixed")
        assert counts == {"texts": 3, "cached": 3, "missing": 0}
