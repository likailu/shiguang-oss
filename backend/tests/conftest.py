import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from backend.config import Config
from backend.main import create_app


@pytest.fixture
def config(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        return Config(
            f"sqlite+pysqlite:///{tmp_path / 'test.sqlite3'}",
            tmp_path / "files",
            bootstrap="test-bootstrap",
        )
    assert make_url(url).database.startswith("sg_test_")
    cfg = Config(url, tmp_path / "files", bootstrap="test-bootstrap")
    with TestClient(create_app(cfg)) as c, c.app.state.db.begin() as conn:
        conn.execute(text("TRUNCATE users, categories, tags, conversations CASCADE"))
        conn.execute(text("UPDATE settings SET revision=0, prefs=NULL"))
    return cfg


@pytest.fixture
def api(config):
    from .test_api import HEADERS, SETUP

    with TestClient(create_app(config), headers=HEADERS) as c:
        assert c.post("/api/auth/setup", json=SETUP).status_code == 200
        yield c
