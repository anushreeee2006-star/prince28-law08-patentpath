"""Embedding client tests: batching, retries, sizing and pacing."""

import json
import math

import httpx
import pytest

from patentpath.config import Settings
from patentpath.ingest.embed import (
    ApiEmbedder,
    EmbeddingError,
    FakeEmbedder,
    TokenPace,
    build_embedder,
    cosine,
    fit,
)


def server(handler):
    seen = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        return handler(body, len(seen))

    client = httpx.AsyncClient(
        transport=httpx.MockTransport(wrapped),
        base_url="https://test",
    )
    return client, seen


def vectors(body, length=8):
    """Return vectors in reverse order to test response ordering."""
    data = [
        {
            "index": i,
            "embedding": [float(len(value))] + [1.0] * (length - 1),
        }
        for i, value in enumerate(body["input"])
    ]
    return httpx.Response(200, json={"data": data[::-1]})


async def no_sleep(seconds: float) -> None:
    pass


def test_fit_keeps_first_numbers_and_restores_length_one():
    short = fit([3.0, 4.0, 100.0, 100.0], 2)
    assert short == [0.6, 0.8]
    assert math.isclose(cosine(short, short), 1.0)

    with pytest.raises(EmbeddingError, match="EMBED_DIMS wants 8"):
        fit([1.0, 2.0], 8)


async def test_texts_are_sent_in_batches_and_come_back_in_order():
    client, seen = server(lambda body, n: vectors(body))
    embedder = ApiEmbedder("", "k", "m-1", 4, batch=2, client=client)

    out = await embedder.embed(["a", "bb", "ccc", "dddd", "eeeee"])

    assert [len(body["input"]) for body in seen] == [2, 2, 1]
    assert all(body["dimensions"] == 4 and body["model"] == "m-1" for body in seen)
    assert len(out) == 5 and all(len(vector) == 4 for vector in out)
    assert [vector[0] for vector in out] == sorted(vector[0] for vector in out)

    await client.aclose()


async def test_429_retries_after_requested_wait_and_401_stops():
    waits = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    def busy_once(body, n):
        if n == 1:
            return httpx.Response(429, headers={"retry-after": "7"}, text="busy")
        return vectors(body)

    client, seen = server(busy_once)
    embedder = ApiEmbedder("", "k", "m", 4, client=client, sleep=sleep)

    assert len(await embedder.embed(["a"])) == 1
    assert waits == [7.0]
    assert len(seen) == 2
    await client.aclose()

    client, seen = server(lambda body, n: httpx.Response(401, text="bad key"))

    with pytest.raises(EmbeddingError) as error:
        await ApiEmbedder("", "k", "m", 4, client=client, sleep=sleep).embed(["a"])

    assert error.value.status == 401
    assert len(seen) == 1
    await client.aclose()


async def test_endpoint_accepting_one_text_at_a_time_is_handled():
    def one_only(body, n):
        if len(body["input"]) > 1:
            return httpx.Response(400, text="only one input")
        return vectors(body)

    client, seen = server(one_only)
    embedder = ApiEmbedder("", "k", "m", 4, batch=3, client=client, sleep=no_sleep)

    assert len(await embedder.embed(["a", "b", "c"])) == 3
    assert embedder.batch == 1
    assert len(seen) == 4
    await client.aclose()

    def first_only(body, n):
        return vectors({"input": body["input"][:1]})

    client, seen = server(first_only)
    embedder = ApiEmbedder("", "k", "m", 4, batch=3, client=client)

    assert len(await embedder.embed(["a", "b", "c"])) == 3
    assert len(seen) == 4
    await client.aclose()


async def test_model_requiring_task_prefix_gets_it():
    client, seen = server(lambda body, n: vectors(body))
    embedder = ApiEmbedder("", "k", "gemini-embedding-2", 4, client=client)

    await embedder.embed(["Path parameters are declared in the path."])
    await embedder.embed(["how to declare a path parameter"], query=True)

    assert seen[0]["input"] == ["title: none | text: Path parameters are declared in the path."]
    assert seen[1]["input"] == ["task: search result | query: how to declare a path parameter"]
    await client.aclose()


async def test_fake_embedder_puts_similar_texts_close():
    fake = FakeEmbedder()
    q, near, far = await fake.embed(
        [
            "declare a path parameter",
            "a path parameter is declared so",
            "banana orchard fruit",
        ]
    )

    assert cosine(q, near) > 0.5 > cosine(q, far)
    assert fake.calls == 1
    assert len(q) == 64


async def test_token_pace_spreads_batches_over_the_minute():
    waits, now = [], [0.0]

    async def sleep(seconds: float) -> None:
        waits.append(round(seconds, 1))
        now[0] += seconds

    pace = TokenPace(6000, clock=lambda: now[0], sleep=sleep)
    await pace.wait(500)
    await pace.wait(500)
    await pace.wait(100)

    assert waits == [5.0, 5.0]


def test_without_a_key_there_is_no_embedder():
    settings = Settings(
        app_env="ci",
        database_url="postgresql://x/y",
        gemini_api_key="",
        embed_api_key="",
        _env_file=None,
    )

    assert build_embedder(settings) is None

    keyed = settings.model_copy(update={"gemini_api_key": "k"})
    made = build_embedder(keyed, "gemini-embedding-2", 256)

    assert (made.model, made.dims, made.batch) == (
        "gemini-embedding-2",
        256,
        settings.embed_batch,
    )
