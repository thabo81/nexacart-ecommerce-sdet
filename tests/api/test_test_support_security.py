"""SEC-018: test-support routes are explicitly gated and fail closed."""

import json
from collections.abc import Callable
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.clock import Clock, ControlledClock, SystemClock
from app.core.config import Settings
from app.core.test_support import ensure_test_support_enabled
from app.main import create_app

TEST_SUPPORT_PATH = "/api/v1/test-support"
SENTINEL_SECRET = "test-support-secret-must-not-leak"


def _app(
    settings_factory: Callable[..., Settings],
    *,
    app_env: str = "test",
    enable_test_support: bool = False,
    clock: Clock | None = None,
) -> tuple[FastAPI, Settings]:
    settings = settings_factory(
        app_env=app_env,
        enable_test_support=enable_test_support,
        database_url=f"postgresql+psycopg://test:{SENTINEL_SECRET}@localhost:5432/test",
    )
    application = create_app(settings, engine=create_engine("sqlite://"), clock=clock)
    return application, settings


def test_sec_t01_local_environment_disabled_returns_404(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(settings_factory, app_env="local")
    with TestClient(app) as client:
        response = client.get(f"{TEST_SUPPORT_PATH}/status")
    assert response.status_code == 404


def test_sec_t02_local_environment_enabled_exposes_status(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(settings_factory, app_env="local", enable_test_support=True)
    with TestClient(app) as client:
        response = client.get(f"{TEST_SUPPORT_PATH}/status")
    assert response.status_code == 200
    assert response.json() == {"status": "enabled", "environment": "local"}


def test_sec_t03_test_environment_disabled_returns_404(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(settings_factory, app_env="test")
    with TestClient(app) as client:
        response = client.get(f"{TEST_SUPPORT_PATH}/status")
    assert response.status_code == 404


def test_sec_t04_test_environment_enabled_exposes_clock_controls(
    settings_factory: Callable[..., Settings],
) -> None:
    initial = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)
    clock = ControlledClock(initial)
    app, _ = _app(
        settings_factory,
        app_env="test",
        enable_test_support=True,
        clock=clock,
    )
    with TestClient(app) as client:
        status = client.get(f"{TEST_SUPPORT_PATH}/status")
        current = client.get(f"{TEST_SUPPORT_PATH}/clock")
        advanced = client.post(
            f"{TEST_SUPPORT_PATH}/clock/advance",
            json={"seconds": 45},
        )
    assert status.json() == {"status": "enabled", "environment": "test"}
    assert current.json() == {"now_utc": initial.isoformat()}
    assert advanced.status_code == 200
    assert advanced.json() == {"now_utc": "2026-12-09T10:30:45+00:00"}


def test_sec_t05_production_with_test_support_disabled_starts_normally(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(settings_factory, app_env="production")
    with TestClient(app) as client:
        response = client.get("/health/live")
    assert response.status_code == 200


def test_sec_t06_production_with_test_support_enabled_fails_startup(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(
        settings_factory,
        app_env="production",
        enable_test_support=True,
    )
    with (
        pytest.raises(RuntimeError, match="Test-support"),
        TestClient(app),
    ):
        pass


def test_sec_t07_requests_outside_allowed_environment_return_404(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(
        settings_factory,
        app_env="production",
        enable_test_support=True,
    )
    client = TestClient(app)
    try:
        response = client.get(f"{TEST_SUPPORT_PATH}/status")
    finally:
        client.close()
        app.state.engine.dispose()
    assert response.status_code == 404
    assert not any(
        getattr(route, "path", "").startswith(TEST_SUPPORT_PATH)
        for route in app.routes
    )


@pytest.mark.parametrize(
    ("app_env", "enabled"),
    [
        ("local", False),
        ("test", False),
        ("production", True),
    ],
)
def test_sec_t08_direct_guard_rejects_unauthorized_configuration(
    settings_factory: Callable[..., Settings],
    app_env: str,
    enabled: bool,
) -> None:
    app, settings = _app(
        settings_factory,
        app_env=app_env,
        enable_test_support=enabled,
    )
    try:
        with pytest.raises(PermissionError):
            ensure_test_support_enabled(settings)
    finally:
        app.state.engine.dispose()


def test_sec_t09_responses_do_not_expose_configuration_secrets(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(settings_factory, enable_test_support=True)
    with TestClient(app) as client:
        status = client.get(f"{TEST_SUPPORT_PATH}/status")
        clock = client.get(f"{TEST_SUPPORT_PATH}/clock")
    for response in (status, clock):
        assert response.status_code == 200
        assert SENTINEL_SECRET not in response.text
        assert "database_url" not in response.text
        assert "password" not in response.text


def test_sec_t10_validation_errors_do_not_echo_submitted_secrets(
    settings_factory: Callable[..., Settings],
    caplog: pytest.LogCaptureFixture,
) -> None:
    app, _ = _app(settings_factory, enable_test_support=True)
    with TestClient(app) as client:
        response = client.post(
            f"{TEST_SUPPORT_PATH}/clock/advance",
            json={"seconds": "not-an-integer", "token": SENTINEL_SECRET},
        )
    assert response.status_code == 422
    assert SENTINEL_SECRET not in response.text
    assert "not-an-integer" not in response.text
    assert SENTINEL_SECRET not in json.dumps(response.json())
    assert SENTINEL_SECRET not in caplog.text


def test_sec_t11_openapi_visibility_is_not_the_security_boundary(
    settings_factory: Callable[..., Settings],
) -> None:
    enabled_app, enabled_settings = _app(settings_factory, enable_test_support=True)
    disabled_app, disabled_settings = _app(settings_factory)
    try:
        assert f"{TEST_SUPPORT_PATH}/status" in enabled_app.openapi()["paths"]
        assert f"{TEST_SUPPORT_PATH}/status" not in disabled_app.openapi()["paths"]
        with pytest.raises(PermissionError):
            ensure_test_support_enabled(disabled_settings)
        with pytest.raises(PermissionError):
            ensure_test_support_enabled(
                enabled_settings.model_copy(update={"app_env": "production"})
            )
    finally:
        enabled_app.state.engine.dispose()
        disabled_app.state.engine.dispose()


def test_clock_advance_returns_400_for_system_clock(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(settings_factory, enable_test_support=True, clock=SystemClock())
    with TestClient(app) as client:
        response = client.post(
            f"{TEST_SUPPORT_PATH}/clock/advance",
            json={"seconds": 1},
        )
    assert response.status_code == 400


def test_create_app_uses_system_clock_by_default(
    settings_factory: Callable[..., Settings],
) -> None:
    app, _ = _app(settings_factory, enable_test_support=True)
    try:
        assert isinstance(app.state.clock, SystemClock)
    finally:
        app.state.engine.dispose()
