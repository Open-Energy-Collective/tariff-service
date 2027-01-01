"""A client on the real seed, and one on a few made-up tariffs."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.v2 import clock
from app.v2.routes import get_store
from app.v2.store import Store
from seed.build_db import build_v2
from seed.check import load_seed_files

TODAY = datetime(2027, 1, 2, tzinfo=UTC)


@pytest.fixture(scope="session")
def real_store(tmp_path_factory) -> Store:
    path = tmp_path_factory.mktemp("seed") / "v2.db"
    build_v2(path, load_seed_files())
    return Store(path)


@pytest.fixture
def client_for(monkeypatch):
    """A client reading the given store on 2 January 2027, with no rate limit."""
    monkeypatch.setattr(clock, "utcnow", lambda: TODAY)
    monkeypatch.setattr(app.state.limiter, "enabled", False)

    def make(store: Store) -> TestClient:
        app.dependency_overrides[get_store] = lambda: store
        return TestClient(app)

    yield make
    app.dependency_overrides.pop(get_store, None)


@pytest.fixture
def client(client_for, real_store) -> TestClient:
    return client_for(real_store)
