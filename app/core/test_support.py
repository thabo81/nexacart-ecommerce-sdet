"""Defense-in-depth guards for non-production test-support operations."""

from app.core.config import Settings


def ensure_test_support_enabled(settings: Settings) -> None:
    """Reject test-support operations unless explicitly enabled in local/test."""
    if settings.app_env not in {"local", "test"} or not settings.enable_test_support:
        raise PermissionError("Test-support functionality is disabled.")
