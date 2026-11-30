"""Measure chunks, update NOTES.md, and optionally inspect random chunks."""

import argparse
import asyncio
from pathlib import Path

from patentpath.config import get_settings
from patentpath.db.chunks import BUCKETS, ChunkRepository
from patentpath.db.session import make_engine, make_sessionmaker
from patentpath.ingest.chunk import STRATEGIES

START, END = "<!-- chunks:start -->", "<!-- chunks:end -->"
ROWS = [
    ("Documents", "documents"),
    ("Chunks", "chunks"),
    ("Parents (bigger context)", "parents"),
    ("Tokens in all chunks", "tokens"),
    ("Smallest", "min"),
    ("10% are below", "p10"),
    ("Median", "median"),
    ("90% are below", "p90"),
    ("Largest", "max"),
    ("Tiny (under 20 tokens)", "tiny"),
    ("Over the limit", "over"),
    ("Exact duplicates", "duplicates"),
]


def table(stats: list[dict], limit: int) -> str:
    head = "| | " + " | ".join(s["strategy"] for s in stats) + " |"
    lines = [head, "|---|" + "---|" * len(stats)]

    for label, key in ROWS:
        lines.append(f"| {label} | " + " | ".join(f"{s[key]:,}" for s in stats) + " |")

    biggest = " | ".join(s["biggest"].replace("|", "/") for s in stats)
    lines.append(f"| Document with most chunks | {biggest} |")

    kinds = sorted({kind for s in stats for kind in s["kinds"]})
    for kind in kinds:
        cells = " | ".join(f"{s['kinds'].get(kind, 0):,}" for s in stats)
        lines.append(f"| of kind `{kind}` | {cells} |")

    lines += ["", f"Chunk limit: {limit} tokens. Histogram (tokens: chunks):", "", "```"]
    edges = [*BUCKETS, None]

    for s in stats:
        lines.append(s["strategy"])
        top = max(s["histogram"]) or 1
        for low, high, count in zip(edges, edges[1:], s["histogram"], strict=False):
            label = f"{low}-{high - 1}" if high else f"{low}+"
            lines.append(f"  {label:>9} {'#' * round(30 * count / top):<30} {count}")

    return "\n".join([*lines, "```"])


def write_notes(path: Path, block: str) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else "# Notes\n"
    body = f"{START}\n{block}\n{END}"

    if START in text and END in text:
        start = text.index(START)
        end = text.index(END) + len(END)
        text = text[:start] + body + text[end:]
    else:
        text = text.rstrip("\n") + f"\n\n## D11 · Chunking: two strategies\n\n{body}\n"

    path.write_text(text, encoding="utf-8")


async def main_async(args: argparse.Namespace) -> int:
    settings = get_settings()
    limit = settings.chunk_tokens
    engine = make_engine(settings)

    try:
        async with make_sessionmaker(engine)() as session:
            repository = ChunkRepository(session)

            if args.spot:
                strategy = args.strategy or settings.chunk_strategy
                samples = await repository.sample(strategy, args.spot, args.seed)

                for row in samples:
                    headings = " > ".join(row["headings"]) or "(no heading)"
                    print(
                        f"\n{'=' * 78}\nchunk {row['id']} · {row['kind']} · {row['tokens']} tokens"
                    )
                    print(f"{row['document']} · page {row['page']} · {headings}\n{'-' * 78}")
                    print(row["text"][:1200])

                return 0

            stats = [await repository.stats(strategy, limit) for strategy in sorted(STRATEGIES)]
    finally:
        await engine.dispose()

    stats = [item for item in stats if item["chunks"]]
    if not stats:
        print("No chunks yet. Run: uv run python scripts/chunk_corpus.py")
        return 1

    block = table(stats, limit)
    print(block)
    write_notes(Path(args.notes), block)
    print(f"\nWritten to {args.notes} between the chunks markers.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--spot", type=int, default=0, help="Print random chunks for inspection")
    parser.add_argument("--strategy", choices=sorted(STRATEGIES))
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--notes", default="NOTES.md")
    args = parser.parse_args()

    if args.spot < 0:
        parser.error("--spot must be zero or greater")

    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
