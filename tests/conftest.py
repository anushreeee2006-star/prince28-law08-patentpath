"""Shared fixtures for ingestion API tests."""

import pytest
from fastapi.testclient import TestClient

from patentpath.api.deps import (
    check_db,
    get_ingest_repo,
    get_manifest,
    get_queue,
    get_repo,
    get_usage_repo,
)
from patentpath.api.main import create_app
from patentpath.config import Settings
from patentpath.llm.gateway import FakeLLM

SAMPLE = [
    {"id": "001", "title": "Alpha guideline", "year": 2023, "kind": "guideline"},
    {"id": "002", "title": "Beta circular", "year": 2024, "kind": "circular"},
    {"id": "003", "title": "Gamma notice", "year": 2025, "kind": "circular"},
]


class FakeRepo:
    """In-memory document repository."""

    def __init__(self, rows):
        self.rows = rows

    async def list(self, *, q, filters, limit, offset):
        rows = [
            row
            for row in self.rows
            if (not q or q.lower() in str(row).lower())
            and all(str(row.get(key)) == value for key, value in filters.items())
        ]
        return len(rows), rows[offset : offset + limit]

    async def get(self, external_id):
        return next((row for row in self.rows if row["id"] == external_id), None)


@pytest.fixture
def settings():
    """Use isolated settings without reading the local .env file."""
    return Settings(
        app_env="ci",
        database_url="postgresql://localhost:5432/unused",
        admin_token="test-token",  # pragma: allowlist secret
        _env_file=None,
    )


@pytest.fixture
def db_state():
    return {"up": True}


class FakeUsage:
    async def by_day(self, days=7):
        return [
            {
                "day": "2026-11-25",
                "calls": 3,
                "errors": 1,
                "fallbacks": 1,
                "tokens_in": 300,
                "tokens_out": 120,
                "cost_inr": 0.0642,
            }
        ]


@pytest.fixture
def llm():
    """Fake model used by API tests."""
    return FakeLLM()


class FakeQueue:
    """Remember queued item IDs without connecting to Redis."""

    def __init__(self):
        self.items: list[int] = []

    async def put(self, item_ids):
        self.items += item_ids
        return len(item_ids)


class FakeIngestRepo:
    """In-memory ingestion repository."""

    def __init__(self):
        self.known = {"f-" + "a" * 20}
        self.jobs: dict[str, list[dict]] = {}
        self.failed = [
            {
                "item": 7,
                "job_id": "old",
                "url": "https://x.test/bad.pdf",
                "path": "data/raw/x/bad.pdf",
                "attempts": 3,
                "error": "parse: corrupt",
            }
        ]

    async def known_ids(self):
        return self.known

    async def create(self, records):
        job_id = f"job{len(self.jobs) + 1}"
        self.jobs[job_id] = records
        return job_id, list(range(1, len(records) + 1))

    async def progress(self, job_id):
        if job_id not in self.jobs:
            return None
        counts = {
            "queued": len(self.jobs[job_id]),
            "running": 0,
            "done": 0,
            "skipped": 0,
            "failed": 0,
        }
        return {"job_id": job_id, "status": "working", "counts": counts}

    async def dead_letter(self, *, job_id=None, limit=50):
        return self.failed[:limit]

    async def failed_records(self):
        return [{"url": item["url"], "path": item["path"]} for item in self.failed]


def manifest_line(n: int, **changes) -> dict:
    record = {
        "url": f"https://x.test/{n}.pdf",
        "source": "x",
        "licence": "CC BY 4.0",
        "path": f"data/raw/x/{n}.pdf",
        "sha256": str(n) * 64,
        "status": "downloaded",
    }
    return record | changes


MANIFEST = [
    manifest_line(1),
    manifest_line(2),
    manifest_line(3, sha256="a" * 64),
    manifest_line(4, status="failed"),
]


@pytest.fixture
def queue():
    return FakeQueue()


@pytest.fixture
def ingest_repo():
    return FakeIngestRepo()


@pytest.fixture
def sample_records():
    """Predictable patent records for API tests."""
    return [
        {
            "id": "TEST001",
            "section": "10",
            "rule": "13",
            "form": "Form 2",
            "fee_category": None,
            "topic": "Patent specification",
        },
        {
            "id": "TEST002",
            "section": "11A",
            "rule": "24A",
            "form": "Form 9",
            "fee_category": None,
            "topic": "Patent publication",
        },
        {
            "id": "TEST003",
            "section": "11B",
            "rule": "24B",
            "form": "Form 18",
            "fee_category": None,
            "topic": "Patent examination",
        },
    ]


class FakeDocumentRepository:
    """In-memory repository for patent API tests."""

    def __init__(self, records):
        self.records = records

    async def list(self, *, q, filters, limit, offset):
        records = self.records

        if q:
            records = [
                record
                for record in records
                if q.casefold() in " ".join(str(value) for value in record.values()).casefold()
            ]

        for key, value in filters.items():
            records = [
                record
                for record in records
                if str(record.get(key, "")).casefold() == value.casefold()
            ]

        total = len(records)
        return total, records[offset : offset + limit]

    async def get(self, external_id):
        return next(
            (record for record in self.records if record["id"] == external_id),
            None,
        )

    async def get_page(self, external_id, page_no):
        if external_id == "TEST001" and page_no == 2:
            return {
                "document_id": external_id,
                "page_no": 2,
                "text": "Patent specification page two.",
                "headings": ["Patent Specification", "Claims"],
            }
        return None


@pytest.fixture
def client(request, settings, db_state, queue, ingest_repo, sample_records):
    app = create_app(settings)

    # Patent endpoint tests use their dedicated records and page fixture.
    if request.node.path.name == "test_api.py":
        repository = FakeDocumentRepository(sample_records)
        app.dependency_overrides[get_repo] = lambda: repository
        app.dependency_overrides[check_db] = lambda: db_state["up"]
    else:
        # Keep the existing shared ingestion/API test setup.
        app.dependency_overrides[get_repo] = lambda: FakeRepo(SAMPLE)
        app.dependency_overrides[check_db] = lambda: db_state["up"]
        app.dependency_overrides[get_usage_repo] = lambda: FakeUsage()
        app.dependency_overrides[get_queue] = lambda: queue
        app.dependency_overrides[get_ingest_repo] = lambda: ingest_repo
        app.dependency_overrides[get_manifest] = lambda: MANIFEST

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
