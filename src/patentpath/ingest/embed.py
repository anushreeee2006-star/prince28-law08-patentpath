"""Turn text into vectors: in batches, at a polite pace, and never twice."""

import asyncio
import hashlib
import math
import re
import time
from collections.abc import Callable
from typing import Protocol

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from patentpath.config import Settings
from patentpath.db.models import Chunk, EmbeddingCache

RETRYABLE = {408, 425, 429, 500, 502, 503, 504}
MAX_INPUT_CHARS = 8000

TEMPLATES = {
    "gemini-embedding-2": (
        "title: none | text: {text}",
        "task: search result | query: {text}",
    )
}


class EmbeddingError(Exception):
    """An embedding request failed."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class Embedder(Protocol):
    model: str
    dims: int

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]: ...


def fit(vector: list[float], dims: int) -> list[float]:
    """Keep the requested dimensions and normalize the vector to length one."""
    if len(vector) < dims:
        raise EmbeddingError(f"EMBED_DIMS wants {dims}, but the model returned {len(vector)}")
    vector = [float(value) for value in vector[:dims]]
    norm = math.sqrt(math.sumprod(vector, vector))
    if norm == 0:
        return [0.0] * dims
    return [value / norm for value in vector]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity for normalized vectors."""
    if len(a) != len(b):
        raise ValueError("Vectors must have the same dimensions")
    return math.sumprod(a, b)


class ApiEmbedder:
    """Call an OpenAI-compatible embeddings endpoint."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        dims: int,
        *,
        batch: int = 16,
        timeout: float = 30.0,
        max_attempts: int = 4,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> None:
        self.model = model
        self.dims = dims
        self.batch = max(1, batch)
        self.max_attempts = max_attempts
        self.requests = 0
        self._sleep = sleep
        self._owns_client = client is None
        self.client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )

    def _prepare(self, text: str, *, query: bool = False) -> str:
        text = text[:MAX_INPUT_CHARS]
        templates = TEMPLATES.get(self.model)
        if templates:
            return templates[1 if query else 0].format(text=text)
        return text

    async def _post(self, texts: list[str]) -> list[list[float]]:
        body = {
            "model": self.model,
            "input": texts,
            "dimensions": self.dims,
        }

        for attempt in range(self.max_attempts):
            self.requests += 1
            try:
                response = await self.client.post("/embeddings", json=body)
            except httpx.TransportError as error:
                if attempt == self.max_attempts - 1:
                    raise EmbeddingError(f"Embedding request failed: {error}") from error
                await self._sleep(min(30.0, 2.0**attempt))
                continue

            if response.status_code == 200:
                try:
                    data = response.json()["data"]
                    if data and all("index" in item for item in data):
                        data.sort(key=lambda item: item["index"])
                    return [item["embedding"] for item in data]
                except (KeyError, TypeError, ValueError) as error:
                    raise EmbeddingError(f"Invalid embeddings response: {error}") from error

            status = response.status_code
            problem = f"HTTP {status}: {response.text[:200]}"
            if status not in RETRYABLE or attempt == self.max_attempts - 1:
                raise EmbeddingError(problem, status)

            retry_after = response.headers.get("Retry-After", "")
            try:
                wait = float(retry_after)
            except (TypeError, ValueError):
                wait = 2.0**attempt
            await self._sleep(min(30.0, wait))

        raise EmbeddingError("Embedding request exhausted its retries")

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        """Embed texts in batches, falling back to one input per request if needed."""
        prepared = [self._prepare(text, query=query) for text in texts]
        output: list[list[float]] = []

        for start in range(0, len(prepared), self.batch):
            group = prepared[start : start + self.batch]

            while True:
                try:
                    vectors = await self._post(group)
                except EmbeddingError as error:
                    if error.status == 400 and len(group) > 1:
                        self.batch = 1
                        break
                    raise

                if len(vectors) != len(group):
                    if len(group) > 1:
                        self.batch = 1
                        break
                    raise EmbeddingError(f"Expected {len(group)} vectors, received {len(vectors)}")

                output.extend(fit(vector, self.dims) for vector in vectors)
                break

            if self.batch == 1 and len(group) > 1:
                for text in group:
                    vectors = await self._post([text])
                    if len(vectors) != 1:
                        raise EmbeddingError("Expected one vector for one input")
                    output.append(fit(vectors[0], self.dims))

        return output

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()


class LocalEmbedder:
    """Optional CPU embedder, loaded only when requested."""

    def __init__(self, name: str, dims: int | None = None) -> None:
        try:
            from fastembed import TextEmbedding
        except ImportError as error:
            raise EmbeddingError(
                "Local embeddings require the optional 'fastembed' package"
            ) from error

        self.name = name
        self.model = f"local:{name}"
        self._model = TextEmbedding(model_name=name)
        self.dims = dims or len(next(self._model.embed(["size"])).tolist())

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        def run() -> list[list[float]]:
            method = self._model.query_embed if query else self._model.embed
            return [fit(vector.tolist(), self.dims) for vector in method(texts)]

        return await asyncio.to_thread(run)


class FakeEmbedder:
    """Deterministic word-hash embeddings for tests and CI."""

    def __init__(self, model: str = "fake-embed", dims: int = 64) -> None:
        self.model = model
        self.dims = dims
        self.calls = 0
        self.texts: list[str] = []

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        self.calls += 1
        self.texts.extend(texts)
        output = []

        for text in texts:
            vector = [0.0] * self.dims
            words = re.findall(r"\w+", text.lower())
            for word in words:
                digest = hashlib.blake2b(word.encode(), digest_size=4).digest()
                slot = int.from_bytes(digest, "big") % self.dims
                vector[slot] += 1.0
            if not words:
                vector[0] = 1.0
            output.append(fit(vector, self.dims))

        return output


def build_embedder(
    settings: Settings,
    model: str | None = None,
    dims: int | None = None,
) -> Embedder | None:
    """Build the configured embedder, or return None when no API key is available."""
    name = model or settings.embed_model
    size = dims or settings.embed_dims

    if name.startswith("local:"):
        return LocalEmbedder(name.removeprefix("local:"), size)

    api_key = settings.embed_api_key or settings.gemini_api_key
    if not api_key:
        return None

    return ApiEmbedder(
        settings.embed_base_url,
        api_key,
        name,
        size,
        batch=settings.embed_batch,
    )


class TokenPace:
    """Spread embedding requests across a per-minute token budget."""

    def __init__(
        self,
        tokens_per_minute: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> None:
        self.rate = max(1.0, tokens_per_minute) / 60.0
        self._clock = clock
        self._sleep = sleep
        self._next = 0.0

    async def wait(self, tokens: int) -> None:
        now = self._clock()
        delay = max(0.0, self._next - now)
        if delay:
            await self._sleep(delay)
        self._next = max(self._next, self._clock()) + max(0, tokens) / self.rate


async def missing(
    session: AsyncSession,
    embedder: Embedder,
    strategy: str,
    document_id: int | None = None,
) -> list[tuple[str, str]]:
    """Return distinct non-parent chunk texts absent from this model's cache."""
    cached = select(EmbeddingCache.sha256).where(
        EmbeddingCache.model == embedder.model,
        EmbeddingCache.dims == embedder.dims,
    )
    statement = (
        select(Chunk.sha256, func.min(Chunk.text).label("text"))
        .where(
            Chunk.strategy == strategy,
            Chunk.kind != "parent",
            Chunk.sha256.not_in(cached),
        )
        .group_by(Chunk.sha256)
        .order_by(func.min(Chunk.id))
    )
    if document_id is not None:
        statement = statement.where(Chunk.document_id == document_id)

    return [(row.sha256, row.text) for row in (await session.execute(statement)).all()]


async def embed_chunks(
    session: AsyncSession,
    embedder: Embedder,
    strategy: str,
    *,
    batch: int = 16,
    pace: TokenPace | None = None,
    limit: int = 0,
    document_id: int | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    """Embed missing chunk texts and persist each batch before continuing."""
    todo = await missing(session, embedder, strategy, document_id)
    if limit > 0:
        todo = todo[:limit]

    counts = {"embedded": 0, "tokens": 0, "batches": 0}

    for start in range(0, len(todo), max(1, batch)):
        group = todo[start : start + max(1, batch)]
        texts = [text for _, text in group]
        size = sum(max(1, len(text) // 4) for text in texts)

        if pace:
            await pace.wait(size)

        vectors = await embedder.embed(texts)
        if len(vectors) != len(group):
            raise EmbeddingError("Embedder returned the wrong number of vectors")

        rows = [
            {
                "sha256": sha,
                "model": embedder.model,
                "dims": embedder.dims,
                "vector": vector,
            }
            for (sha, _), vector in zip(group, vectors, strict=True)
        ]

        statement = (
            insert(EmbeddingCache)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["sha256", "model", "dims"])
        )
        await session.execute(statement)
        await session.commit()

        counts["embedded"] += len(group)
        counts["tokens"] += size
        counts["batches"] += 1

        if progress:
            progress(counts["embedded"], len(todo))

    return counts


async def cache_counts(
    session: AsyncSession,
    embedder: Embedder,
    strategy: str,
) -> dict[str, int]:
    """Count distinct chunk texts and how many are already cached."""
    texts = await session.scalar(
        select(func.count(func.distinct(Chunk.sha256))).where(
            Chunk.strategy == strategy,
            Chunk.kind != "parent",
        )
    )
    total = texts or 0
    todo = len(await missing(session, embedder, strategy))
    return {"texts": total, "cached": total - todo, "missing": todo}
