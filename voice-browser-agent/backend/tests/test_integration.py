"""
Integration tests for the Voice Browser Agent backend.

These tests require a running asyncio event loop and a live server or
in-process ASGI transport.  They CANNOT run inside the sandbox (sandbox
blocks asyncio.run()).

Run these manually AFTER the backend is started:

    cd backend
    .venv/Scripts/uvicorn app.main:app --host 127.0.0.1 --port 8000

Then in a second terminal:

    .venv/Scripts/pytest tests/test_integration.py -v

Or, to test in-process without a live server (requires event loop support):

    .venv/Scripts/pytest tests/test_integration.py -v -p no:sandbox

No paid model calls are made in any of these tests.
"""
from __future__ import annotations

import json
import pytest
import pytest_asyncio
import httpx

from app.main import app
from app.services.task_repository import get_task_repository
from app.services.connection_manager import get_connection_manager


@pytest_asyncio.fixture(autouse=True)
async def reset_state() -> None:
    """Reset shared singletons before each test."""
    get_task_repository()._tasks.clear()
    get_connection_manager()._connections.clear()
    yield


@pytest_asyncio.fixture
async def client() -> httpx.AsyncClient:
    """In-process async HTTP client using ASGITransport."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


# ---------------------------------------------------------------------------
# Health endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_health_returns_ok(client: httpx.AsyncClient) -> None:
    """GET /health returns 200 {"status": "ok"}."""
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# Task creation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_task_returns_201(client: httpx.AsyncClient) -> None:
    r = await client.post("/tasks", json={"command": "Open the contact page."})
    assert r.status_code == 201
    data = r.json()
    assert "task_id" in data
    assert data["status"] == "created"
    assert data["version"] == 1


@pytest.mark.asyncio
async def test_create_task_blank_command_returns_422(client: httpx.AsyncClient) -> None:
    r = await client.post("/tasks", json={"command": "   "})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_create_task_missing_command_returns_422(client: httpx.AsyncClient) -> None:
    r = await client.post("/tasks", json={})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_create_task_too_long_returns_422(client: httpx.AsyncClient) -> None:
    r = await client.post("/tasks", json={"command": "x" * 4097})
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# Task retrieval
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_task_returns_created_task(client: httpx.AsyncClient) -> None:
    create = await client.post("/tasks", json={"command": "Summarise this page."})
    tid = create.json()["task_id"]
    get = await client.get(f"/tasks/{tid}")
    assert get.status_code == 200
    assert get.json()["task_id"] == tid


@pytest.mark.asyncio
async def test_get_unknown_task_returns_404(client: httpx.AsyncClient) -> None:
    r = await client.get("/tasks/does-not-exist")
    assert r.status_code == 404
