from sqlalchemy import func, select

from patentpath.db.chunks import ChunkRepository
from patentpath.db.models import Chunk, Document, Page
from patentpath.ingest.chunk import Piece


async def make_document(session, external_id="chunk-test"):
    document = Document(
        external_id=external_id,
        title="Test patent document",
        source_url="https://example.com/patent",
        licence="CC BY 4.0",
        doc_type="guideline",
        sha256="a" * 64,
        metadata_={"year": 2025},
    )
    session.add(document)
    await session.flush()

    session.add_all(
        [
            Page(
                document_id=document.id,
                page_no=1,
                text="First page content",
                headings=["Introduction"],
            ),
            Page(
                document_id=document.id,
                page_no=2,
                text="Second page content",
                headings=["Claims"],
            ),
        ]
    )
    await session.commit()
    return document


def make_piece(text, ordinal=0, kind="text", parent_id=None):
    return Piece(
        text=text,
        kind=kind,
        ordinal=ordinal,
        page_no=1,
        page_end=1,
        headings=["Introduction"],
        parent_id=parent_id,
    )


async def test_replace_persists_chunks_and_parent_child_links(db_session_factory):
    async with db_session_factory() as session:
        document = await make_document(session)
        repository = ChunkRepository(session)

        pieces = [
            make_piece("Parent section", ordinal=0, kind="parent"),
            make_piece("Child section", ordinal=0, parent_id=0),
        ]

        await repository.replace(document, "structure", pieces)
        await session.commit()

        chunks = list(
            (
                await session.scalars(
                    select(Chunk).where(Chunk.document_id == document.id).order_by(Chunk.ordinal)
                )
            ).all()
        )

        assert len(chunks) == 2
        parent = next(chunk for chunk in chunks if chunk.kind == "parent")
        child = next(chunk for chunk in chunks if chunk.kind == "text")
        assert child.parent_id == parent.id
        assert parent.text == "Parent section"
        assert child.text == "Child section"


async def test_replace_replaces_existing_chunks_without_duplicates(db_session_factory):
    async with db_session_factory() as session:
        document = await make_document(session)
        repository = ChunkRepository(session)

        await repository.replace(
            document,
            "fixed",
            [make_piece("Original chunk")],
        )
        await session.commit()

        await repository.replace(
            document,
            "fixed",
            [make_piece("Replacement chunk")],
        )
        await session.commit()

        count = await session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(
                Chunk.document_id == document.id,
                Chunk.strategy == "fixed",
            )
        )
        chunks = list(
            (
                await session.scalars(
                    select(Chunk).where(
                        Chunk.document_id == document.id,
                        Chunk.strategy == "fixed",
                    )
                )
            ).all()
        )

        assert count == 1
        assert chunks[0].text == "Replacement chunk"


async def test_exists_checks_the_requested_strategy(db_session_factory):
    async with db_session_factory() as session:
        document = await make_document(session)
        repository = ChunkRepository(session)

        assert not await repository.exists(document.id, "structure")

        await repository.replace(
            document,
            "structure",
            [make_piece("Structured chunk")],
        )
        await session.commit()

        assert await repository.exists(document.id, "structure")
        assert not await repository.exists(document.id, "fixed")


async def test_refresh_metadata_updates_existing_chunks(db_session_factory):
    async with db_session_factory() as session:
        document = await make_document(session)
        repository = ChunkRepository(session)

        await repository.replace(
            document,
            "structure",
            [make_piece("Metadata test chunk")],
        )
        await session.commit()

        document.metadata_ = {
            "year": 2026,
            "extract": {"status": "success"},
            "parser": {"version": "1"},
            "summary": "Do not copy this",
        }
        await session.flush()

        refreshed = await repository.refresh_metadata(document.id)
        await session.commit()

        chunk = await session.scalar(select(Chunk).where(Chunk.document_id == document.id))

        assert refreshed == 1
        assert chunk.metadata_["year"] == 2026
        assert chunk.metadata_["doc_type"] == "guideline"
        assert "extract" not in chunk.metadata_
        assert "parser" not in chunk.metadata_
        assert "summary" not in chunk.metadata_
