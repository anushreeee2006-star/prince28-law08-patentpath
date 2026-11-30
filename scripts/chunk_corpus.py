"""Chunk parsed documents using the selected strategy."""

import argparse
import asyncio
import time

from patentpath.config import get_settings
from patentpath.db.chunks import ChunkRepository
from patentpath.db.session import AsyncSessionLocal, engine
from patentpath.ingest.chunk import chunk_pages


async def run(
    strategy: str,
    tokens: int,
    overlap: int,
    rebuild: bool,
) -> None:
    started = time.perf_counter()
    total_chunks = 0
    processed = 0

    async with AsyncSessionLocal() as session:
        repository = ChunkRepository(session)
        documents = await repository.todo(strategy, rebuild=rebuild)

        if not documents:
            print(f"Nothing to do. All parsed documents have {strategy} chunks.")
            return

        print(f"Documents to chunk: {len(documents)}")
        print(f"Strategy: {strategy} | Tokens: {tokens} | Overlap: {overlap}")

        for document in documents:
            pages = await repository.pages(document.id)

            if not pages:
                print(f"Skipping document {document.id}: no pages")
                continue

            pieces = chunk_pages(
                pages,
                strategy=strategy,
                max_tokens=tokens,
                overlap=overlap,
            )
            count = await repository.replace(document, strategy, pieces)
            await session.commit()

            processed += 1
            total_chunks += count
            print(f"[{processed}/{len(documents)}] {document.title}: {count} chunks")

    elapsed = time.perf_counter() - started
    print(f"Finished: {processed} documents, {total_chunks} chunks in {elapsed:.1f}s.")


async def main() -> None:
    settings = get_settings()

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strategy",
        choices=("fixed", "structure"),
        default=settings.chunk_strategy,
    )
    parser.add_argument("--tokens", type=int, default=settings.chunk_tokens)
    parser.add_argument("--overlap", type=int, default=settings.chunk_overlap)
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Replace existing chunks for this strategy.",
    )
    args = parser.parse_args()

    try:
        await run(args.strategy, args.tokens, args.overlap, args.rebuild)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
