import asyncio

from sqlalchemy import text

from patentpath.db.session import engine


async def main() -> None:
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT model, dims, COUNT(*) AS vectors "
                    "FROM embedding_cache GROUP BY model, dims"
                )
            )

            rows = result.all()

            print("Embedding cache:")
            if not rows:
                print("No vectors saved yet.")
            for row in rows:
                print(f"Model: {row.model}, Dimensions: {row.dims}, Vectors: {row.vectors}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
