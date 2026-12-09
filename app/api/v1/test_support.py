"""Explicitly gated test-support endpoints for local and test environments."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from app.core.clock import ControlledClock
from app.core.config import Settings
from app.core.test_support import ensure_test_support_enabled

router = APIRouter(prefix="/test-support", tags=["test-support"])


class ClockAdvanceRequest(BaseModel):
    """Strict payload for advancing a controlled application clock."""

    model_config = ConfigDict(extra="forbid", strict=True)

    seconds: int


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    ensure_test_support_enabled(settings)
    return settings


@router.get("/status")
def test_support_status(request: Request) -> dict[str, str]:
    """Report that explicitly enabled test-support routes are mounted."""
    settings = _settings(request)
    return {"status": "enabled", "environment": settings.app_env}


@router.get("/clock")
def get_clock(request: Request) -> dict[str, str]:
    """Return the application's current UTC time as an ISO-8601 string."""
    _settings(request)
    return {"now_utc": request.app.state.clock.now_utc().isoformat()}


@router.post("/clock/advance")
def advance_clock(payload: ClockAdvanceRequest, request: Request) -> dict[str, str]:
    """Advance the application clock when a ControlledClock was injected."""
    _settings(request)
    clock = request.app.state.clock
    if not isinstance(clock, ControlledClock):
        raise HTTPException(status_code=400, detail="The application clock is not controllable.")
    return {"now_utc": clock.advance(payload.seconds).isoformat()}
