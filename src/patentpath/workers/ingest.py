"""One job = one document: get the file, parse it, extract its record, store it.

A job can run twice (the worker died, or a retry). That is safe, because it
checks what is already in the database: a document is identified by its content.
"""

import asyncio
import hashlib
import logging
import re
import tempfile
import time
from pathlib import Path

import httpx
from arq import Retry
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from patentpath.db.chunks import ChunkRepository
from patentpath.db.models import Document, IngestItem
from patentpath.ingest.chunk import chunk_pages
from patentpath.ingest.embed import EmbeddingError, embed_chunks
from patentpath.ingest.fetch import (
    RETRYABLE,
    HostGate,
    Robots,
    Source,
    fetch_one,
)
from patentpath.ingest.parse import ParseError, parse_file
from patentpath.ingest.store import document_id, save_document, save_failure
from patentpath.llm.extract import document_text, extract, save
from patentpath.llm.gateway import LLMUnavailable

logger = logging.getLogger("patentpath.worker")
GITHUB_BLOB = re.compile(r"^https://github\.com/([^/]+/[^/]+)/blob/[^/]+/(.+)$")


class Permanent(Exception):
    """This document will never work, however often we try: no retry."""


def plan(
    records: list[dict],
    done_ids: set[str],
    *,
    source: str = "",
    limit: int | None = None,
) -> list[dict]:
    """Which manifest records need a job: downloaded, wanted, and not ingested."""
    todo, seen = [], set(done_ids)
    for record in records:
        if record.get("status") != "downloaded" or (source and record.get("source") != source):
            continue
        doc_id = document_id(record["sha256"])
        if doc_id in seen:
            continue
        seen.add(doc_id)
        todo.append(record)
    return todo[:limit] if limit else todo


def raw_url(record: dict) -> str:
    """Where a worker without your laptop's files can download this document."""
    match = GITHUB_BLOB.match(record["url"])
    if record.get("via") == "git" and match and record.get("commit"):
        return f"https://raw.githubusercontent.com/{match[1]}/{record['commit']}/{match[2]}"
    return record["url"]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class Pace:
    """At most `per_minute` passes a minute, shared by all jobs of this worker."""

    def __init__(
        self,
        per_minute: float,
        clock=time.monotonic,
        sleep=asyncio.sleep,
    ) -> None:
        self._gap, self._clock, self._sleep = 60 / per_minute, clock, sleep
        self._next = 0.0

    async def wait(self) -> None:
        now = self._clock()
        delay = max(0.0, self._next - now)
        self._next = max(now, self._next) + self._gap
        if delay:
            await self._sleep(delay)


async def get_file(
    record: dict,
    folder: Path,
    client: httpx.AsyncClient,
    sleep=asyncio.sleep,
) -> Path:
    """The file from disk if it is there; otherwise download it into `folder`."""
    path = Path(record["path"])
    if path.is_file():
        return path
    if record.get("via") == "manual":
        raise Permanent("downloaded by hand: this file exists only on the original computer")

    source = Source(
        raw_url(record),
        record["source"],
        record.get("licence", ""),
        record.get("title", ""),
    )
    result = await fetch_one(
        client,
        source,
        root=folder,
        raw_dir=folder / "raw",
        robots=Robots(client),
        gate=HostGate(0.5, sleep),
        slots=asyncio.Semaphore(1),
        max_attempts=2,
        sleep=sleep,
    )
    if result["status"] == "downloaded":
        return folder / result["path"]

    problem = f"download {result['status']}: {result.get('error', '')}"
    if result["status"] == "blocked":
        raise Permanent(problem)

    match = re.match(r"HTTP (\d{3})\b", result.get("error", ""))
    if match and int(match.group(1)) not in RETRYABLE:
        raise Permanent(problem)

    raise RuntimeError(problem)


async def process(
    ctx: dict,
    session: AsyncSession,
    item: IngestItem,
) -> tuple[str, int]:
    """Fetch, parse, extract, and chunk one document idempotently."""
    record = dict(item.record)
    with tempfile.TemporaryDirectory() as folder:
        path = await get_file(record, Path(folder), ctx["http"])
        record["sha256"] = await asyncio.to_thread(sha256_of, path)
        doc_id = document_id(record["sha256"])
        document = await session.scalar(select(Document).where(Document.external_id == doc_id))
        status = "skipped"
        if document is None:
            try:
                parsed = await asyncio.to_thread(parse_file, path)
            except ParseError as error:
                await save_failure(session, record, error)
                raise Permanent(f"parse: {error.reason}") from error
            await save_document(session, record, parsed)
            document = await session.scalar(select(Document).where(Document.external_id == doc_id))
            status = "done"

    if document is None:
        raise RuntimeError(f"document {doc_id} was not available after saving")

    pages = int(document.metadata_.get("pages", 0))
    task = ctx.get("extract")
    note = document.metadata_.get("extract") or {}
    extraction_problem: Exception | None = None
    extraction_succeeded = False

    if task and (note.get("prompt") != task["version"] or "error" in note):
        await ctx["pace"].wait()
        text = await document_text(session, document, task["chars"])
        try:
            result = await extract(
                ctx["gateway"],
                task["prompt"],
                task["version"],
                text,
                use_schema=True,
            )
        except LLMUnavailable as error:
            await save(
                session,
                document,
                prompt_version=task["version"],
                error=str(error),
            )
            extraction_problem = error
        except Exception as error:
            await save(
                session,
                document,
                prompt_version=task["version"],
                error=str(error),
            )
            extraction_problem = Permanent(f"extract: {str(error)[:200]}")
        else:
            await save(
                session,
                document,
                prompt_version=task["version"],
                extraction=result,
            )
            extraction_succeeded = True
            status = "done"

    chunks = ChunkRepository(session)
    strategy = ctx["settings"].chunk_strategy

    if await chunks.exists(document.id, strategy):
        if extraction_succeeded:
            await chunks.refresh_metadata(document.id)
            await session.commit()
    else:
        pieces = chunk_pages(
            await chunks.pages(document.id),
            strategy,
            ctx["settings"].chunk_tokens,
            ctx["settings"].chunk_overlap,
        )
        await chunks.replace(document, strategy, pieces)
        await session.commit()
        status = "done"

    embedder = ctx.get("embedder")
    if embedder is not None:
        try:
            await embed_chunks(
                session,
                embedder,
                strategy,
                batch=ctx["settings"].embed_batch,
                pace=ctx["embed_pace"],
                document_id=document.id,
            )
        except EmbeddingError as error:
            if error.status in (400, 401, 403, 404):
                raise Permanent(f"embedding: {error}") from error
            raise
    if extraction_problem is not None:
        raise extraction_problem

    return status, pages


async def ingest_document(ctx: dict, item_id: int) -> str:
    """The function the worker runs for every queued item. It never loses an item."""
    max_tries = ctx["settings"].ingest_max_tries
    async with ctx["sessionmaker"]() as session:
        item = await session.get(IngestItem, item_id)
        if item is None or item.status not in ("queued", "running"):
            return "ignored"
        if item.attempts >= max_tries:
            item.status = "failed"
            item.error = f"gave up: started {item.attempts} times and never finished"
            await session.commit()
            return "failed"

        item.status, item.attempts = "running", item.attempts + 1
        attempt = item.attempts
        await session.commit()

        try:
            item.status, item.pages = await process(ctx, session, item)
            item.error = ""
        except Permanent as error:
            await session.rollback()
            item.status, item.error = "failed", str(error)[:500]
        except Exception as error:
            await session.rollback()
            reason = f"{type(error).__name__}: {error}"[:500]
            if attempt >= max_tries:
                item.status, item.error = (
                    "failed",
                    f"gave up after {attempt} attempts: {reason}",
                )
            else:
                item.status, item.error = "queued", f"try {attempt} failed: {reason}"
                await session.commit()
                logger.warning("item %s will be retried: %s", item_id, reason)
                raise Retry(defer=attempt * 30) from error

        await session.commit()
        logger.info("item %s %s", item_id, item.status)
        return item.status
