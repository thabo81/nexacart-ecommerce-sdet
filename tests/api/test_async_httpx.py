"""TEST-002: async HTTPX client and FastAPI lifespan infrastructure."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.engine import Engine


@pytest.fixture
def anyio_backend() -> str:
    """Use asyncio consistently; this project does not require the Trio backend."""
    return "asyncio"


pytestmark = pytest.mark.anyio


async def test_health_live_returns_expected_response(
    api_client: httpx.AsyncClient,
) -> None:
    """The async client can call the liveness endpoint without database access."""
    response = await api_client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert str(api_client.base_url) == "http://test"


@pytest.mark.parametrize(
    "api_base_url",
    [
        "http://test",
        "http://nexacart-test",
    ],
)
async def test_api_base_url_is_configurable(
    api_client: httpx.AsyncClient,
    api_base_url: str,
) -> None:
    """The api_base_url fixture can be overridden by test parametrization."""
    assert str(api_client.base_url) == api_base_url


async def test_lifespan_context_enters_and_disposes_engine(
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Entering the lifespan context and exiting it disposes the app's engine."""
    engine = cast(Engine, app.state.engine)
    dispose_calls: list[bool] = []
    original_dispose = engine.dispose

    def tracked_dispose(close: bool = True) -> None:
        dispose_calls.append(close)
        original_dispose(close=close)

    monkeypatch.setattr(engine, "dispose", tracked_dispose)

    async with app.router.lifespan_context(app):
        # Reaching this assertion proves the lifespan context has been entered.
        assert app.state.engine is engine
        assert dispose_calls == []

    # The application's existing lifespan handler disposes the engine on exit.
    assert dispose_calls == [True]


async def test_client_closes_before_lifespan_shutdown(
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify the required ordering: client closes before app lifespan shutdown."""
    events: list[str] = []
    original_lifespan = app.router.lifespan_context
    engine = cast(Engine, app.state.engine)
    original_dispose = engine.dispose

    def tracked_dispose(close: bool = True) -> None:
        events.append("engine_disposed")
        original_dispose(close=close)

    @asynccontextmanager
    async def tracked_lifespan(application: FastAPI) -> AsyncIterator[None]:
        events.append("startup")
        try:
            async with original_lifespan(application):
                yield
        finally:
            events.append("lifespan_shutdown")

    monkeypatch.setattr(engine, "dispose", tracked_dispose)
    monkeypatch.setattr(app.router, "lifespan_context", tracked_lifespan)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            assert not client.is_closed
            events.append("client_open")

        assert client.is_closed
        events.append("client_closed")

    assert events == [
        "startup",
        "client_open",
        "client_closed",
        "engine_disposed",
        "lifespan_shutdown",
    ]


async def test_api_client_is_open_while_fixture_is_active(
    api_client: httpx.AsyncClient,
) -> None:
    """The shared async client remains open and usable during the test."""
    assert not api_client.is_closed

    response = await api_client.get("/health/live")

    assert response.status_code == 200
    assert not api_client.is_closed
    # The api_client fixture asserts closure after this test yields control
    # back to pytest and before the application lifespan shuts down.


async def test_exception_path_closes_client_and_disposes_engine(
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nested async contexts clean up the client and app even after an exception."""
    engine = cast(Engine, app.state.engine)
    dispose_calls: list[bool] = []
    original_dispose = engine.dispose
    client: httpx.AsyncClient | None = None

    def tracked_dispose(close: bool = True) -> None:
        dispose_calls.append(close)
        original_dispose(close=close)

    monkeypatch.setattr(engine, "dispose", tracked_dispose)

    with pytest.raises(RuntimeError, match="intentional test exception"):
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as active_client,
        ):
            client = active_client
            raise RuntimeError("intentional test exception")

    assert client is not None
    assert client.is_closed
    assert dispose_calls == [True]
