import os

# Tests never call a real model: force MockTutor in app.agent.runtime regardless of ../.env.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
# Trigger tests use the real-use reading threshold the eval labels describe (the demo default is 30 s).
os.environ["PROACTIVE_DWELL_S"] = "240"
# End-to-end auth tests (tests/test_auth_db.py) run only against a throwaway database.
if os.environ.get("TEST_DATABASE_URL"):
    import tempfile

    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="metis-test-")


import pytest  # noqa: E402

from app.auth.deps import current_user, doc_access  # noqa: E402
from app.auth.service import AuthUser  # noqa: E402

TEST_USER = AuthUser(id="00000000-0000-0000-0000-0000000000aa", email="test@example.com")


class _AllowAll:
    async def require(self, user, doc_id: str) -> str:
        return doc_id


@pytest.fixture(autouse=True)
def _signed_in(request):
    """API tests run as a signed-in owner of every document. Tests marked `real_auth` use the real checks."""
    from app.main import app

    if request.node.get_closest_marker("real_auth"):
        yield
        return
    app.dependency_overrides[current_user] = lambda: TEST_USER
    app.dependency_overrides[doc_access] = lambda: _AllowAll()
    yield
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides.pop(doc_access, None)
