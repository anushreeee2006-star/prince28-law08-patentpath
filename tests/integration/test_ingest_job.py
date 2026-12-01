"""The ingest job against real PostgreSQL: done, skipped, failed, and retried."""

from typing import Literal

import pytest
from arq import Retry
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from patentpath.config import Settings
from patentpath.db.ingest_jobs import IngestRepository
from patentpath.db.models import (
    Chunk,
    Document,
    EmbeddingCache,
    IngestItem,
    ParseFailure,
)
from patentpath.ingest.embed import FakeEmbedder, TokenPace, embed_chunks
from patentpath.llm.gateway import FakeLLM, LLMError, LLMGateway
from patentpath.workers.ingest import Pace, ingest_document

GOOD = (
    '{"doc_kind": "rule", "language": "en", '
    '"summary": "A guide to patent fee rules and filing requirements.", '
    '"topics": ["fees"]}'
)


class Notice(BaseModel):
    kind: Literal["circular", "guideline"]
    topics: list[str]


async def no_sleep(seconds: float) -> None:
    pass


@pytest.fixture
async def world(
    db_session_factory: async_sessionmaker,
    test_database_url: str,
    tmp_path,
):
    """A clean database, local test files, and everything a job needs."""
    settings = Settings(
        app_env="ci",
        database_url=test_database_url,
        _env_file=None,
    )

    (tmp_path / "fees.md").write_text(
        "# Fee rules\n\nFees change in 2024.",
        encoding="utf-8",
    )
    (tmp_path / "broken.pdf").write_bytes(b"this is not a pdf")

    def record(name: str, **changes) -> dict:
        base = {
            "url": f"https://x.test/{name}",
            "source": "x",
            "licence": "CC BY 4.0",
            "via": "http",
            "path": str(tmp_path / name),
            "sha256": "0" * 64,
            "status": "downloaded",
        }
        return base | changes

    llm = FakeLLM()
    ctx = {
        "settings": settings,
        "sessionmaker": db_session_factory,
        "http": None,
        "pace": Pace(6000, sleep=no_sleep),
        "embedder": FakeEmbedder(),
        "embed_pace": TokenPace(settings.embed_tpm, sleep=no_sleep),
        "gateway": LLMGateway([llm], sleep=no_sleep),
        "extract": {
            "schema": Notice,
            "prompt": "Fill.",
            "version": "extract_v1",
            "chars": 6000,
        },
    }

    async def queue(*records: dict) -> tuple[str, list[int]]:
        async with db_session_factory() as session:
            return await IngestRepository(session).create(list(records))

    async def item(item_id: int) -> IngestItem:
        async with db_session_factory() as session:
            return await session.get(IngestItem, item_id)

    async def count(table) -> int:
        async with db_session_factory() as session:
            return await session.scalar(select(func.count()).select_from(table))

    yield {
        "ctx": ctx,
        "llm": llm,
        "record": record,
        "queue": queue,
        "item": item,
        "count": count,
    }


@pytest.mark.asyncio
async def test_a_document_is_ingested_once_however_often_its_job_runs(world):
    ctx, llm = world["ctx"], world["llm"]
    job_id, (first,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [GOOD]

    assert await ingest_document(ctx, first) == "done", (await world["item"](first)).error
    done = await world["item"](first)
    assert (done.status, done.attempts, done.pages, done.error) == ("done", 1, 1, "")

    embedder = ctx["embedder"]
    embedding_calls = embedder.calls
    assert embedding_calls > 0
    assert await world["count"](EmbeddingCache) > 0
    assert await ingest_document(ctx, first) == "ignored"

    _, (again,) = await world["queue"](world["record"]("fees.md"))
    assert await ingest_document(ctx, again) == "skipped"
    assert await world["count"](Document) == 1
    assert llm.calls == 1

    async with ctx["sessionmaker"]() as session:
        document = await session.scalar(select(Document))
        assert document is not None
        cached = await embed_chunks(
            session,
            ctx["embedder"],
            ctx["settings"].chunk_strategy,
            pace=ctx["embed_pace"],
            document_id=document.id,
        )
        assert cached["embedded"] == 0
        assert ctx["embedder"].calls == embedding_calls
        progress = await IngestRepository(session).progress(job_id)

    assert document.metadata_["doc_kind"] == "rule"
    assert document.title == "Fee rules"
    assert progress["status"] == "finished"
    assert progress["counts"]["done"] == 1
    assert progress["pages"] == 1
    assert progress["dead_letter"] == []


@pytest.mark.asyncio
async def test_a_poison_message_goes_to_the_dead_letter_list_without_retrying(world):
    ctx = world["ctx"]
    by_hand = world["record"](
        "not-on-this-machine.pdf",
        via="manual",
    )
    job_id, (broken, missing) = await world["queue"](
        world["record"]("broken.pdf"),
        by_hand,
    )

    assert await ingest_document(ctx, broken) == "failed"
    assert await ingest_document(ctx, missing) == "failed"
    assert (await world["item"](broken)).error.startswith("parse: ")
    assert "by hand" in (await world["item"](missing)).error
    assert await world["count"](ParseFailure) == 1
    assert await world["count"](Document) == 0

    async with ctx["sessionmaker"]() as session:
        repo = IngestRepository(session)
        progress = await repo.progress(job_id)
        assert progress["status"] == "finished"
        assert progress["counts"]["failed"] == 2
        assert {entry["attempts"] for entry in progress["dead_letter"]} == {1}
        assert len(await repo.known_ids()) == 1
        assert len(await repo.failed_records()) == 2


@pytest.mark.asyncio
async def test_a_temporary_failure_is_retried_and_only_then_given_up(world):
    ctx, llm = world["ctx"], world["llm"]
    _, (item_id,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [LLMError("HTTP 429: slow down", retryable=False)] * 3

    with pytest.raises(Retry):
        await ingest_document(ctx, item_id)

    waiting = await world["item"](item_id)
    assert (waiting.status, waiting.attempts) == ("queued", 1)
    assert "429" in waiting.error
    assert await world["count"](Document) == 1

    async with ctx["sessionmaker"]() as session:
        assert await IngestRepository(session).open_item_ids() == [item_id]

    with pytest.raises(Retry):
        await ingest_document(ctx, item_id)

    assert await ingest_document(ctx, item_id) == "failed"
    assert "gave up after 3 attempts" in (await world["item"](item_id)).error

    _, (later,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [GOOD]
    ctx["gateway"] = LLMGateway([llm], sleep=no_sleep)
    assert await ingest_document(ctx, later) == "done"
    assert await world["count"](Document) == 1


@pytest.mark.asyncio
async def test_a_document_that_keeps_killing_the_worker_is_given_up(world):
    ctx = world["ctx"]
    _, (item_id,) = await world["queue"](world["record"]("fees.md"))

    async with ctx["sessionmaker"]() as session:
        item = await session.get(IngestItem, item_id)
        item.status, item.attempts = "running", 3
        await session.commit()

    assert await ingest_document(ctx, item_id) == "failed"
    assert "never finished" in (await world["item"](item_id)).error
    assert await world["count"](Document) == 0


@pytest.mark.asyncio
async def test_chunks_survive_extraction_failure_and_refresh_after_retry(world):
    ctx, llm = world["ctx"], world["llm"]
    _, (item_id,) = await world["queue"](world["record"]("fees.md"))

    llm.script = [LLMError("HTTP 429: slow down", retryable=False)]

    with pytest.raises(Retry):
        await ingest_document(ctx, item_id)

    assert await world["count"](Chunk) > 0

    llm.script = [GOOD]
    ctx["gateway"] = LLMGateway([llm], sleep=no_sleep)

    assert await ingest_document(ctx, item_id) == "done"

    async with ctx["sessionmaker"]() as session:
        document = await session.scalar(select(Document))
        chunks = list((await session.scalars(select(Chunk))).all())

    assert chunks
    assert document.metadata_["doc_kind"] == "rule"
    assert all(chunk.metadata_["doc_kind"] == "rule" for chunk in chunks)
