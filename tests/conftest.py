import os
import tempfile
from pathlib import Path

# Isolate tests onto a temporary SQLite DB & deterministic test API token BEFORE importing app modules
_TEST_TMP_DIR = Path(tempfile.mkdtemp(prefix="rudra_pytest_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_TMP_DIR / 'rudra_test.db').as_posix()}"
os.environ["RUDRA_API_TOKEN"] = "rudra-pytest-token-0123456789abcdef"
os.environ["RUDRA_REQUIRE_AUTH"] = "true"
os.environ["RUDRA_LAPTOP_RELAY_MODE"] = "false"

import pytest  # noqa: E402

import app.db.models  # noqa: E402, F401
from app.db.base import Base  # noqa: E402
from app.db.database import engine  # noqa: E402


@pytest.fixture(autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {os.environ['RUDRA_API_TOKEN']}"}
