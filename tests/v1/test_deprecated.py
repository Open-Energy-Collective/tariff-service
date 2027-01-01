"""/api/v1 is deprecated from 0.15.0 and will be switched off on 30 January 2027 (#152)."""

import ast
from pathlib import Path

import pytest

from app.config import DATA_DIR
from app.main import app
from app.v1.database import engine

ROOT = Path(__file__).resolve().parents[2]
HEADERS = {
    "deprecation": "@1798848000",  # 2027-01-02, RFC 9745
    "sunset": "Sat, 30 Jan 2027 00:00:00 GMT",  # RFC 8594
    "link": '</docs>; rel="successor-version"',
}


def _sent(response) -> dict[str, str | None]:
    return {name: response.headers.get(name) for name in HEADERS}


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/api/v1/health", 200),
        ("/api/v1/tariffs/energex", 200),
        ("/api/v1/tariffs/nobody", 404),
        ("/api/v1/nothing", 404),
        ("/api/v1/calculate/current-rate", 422),
    ],
)
def test_every_v1_response_is_deprecated(client, path, status):
    response = client.get(path)
    assert response.status_code == status
    assert _sent(response) == HEADERS


def test_a_v1_rate_limit_response_is_deprecated(client):
    app.state.limiter.reset()
    app.state.limiter.enabled = True
    responses = [client.get("/api/v1/health") for _ in range(21)]
    app.state.limiter.reset()
    assert responses[-1].status_code == 429
    assert _sent(responses[-1]) == HEADERS


@pytest.mark.parametrize("path", ["/nothing", "/api/v2/nothing", "/api/v10/nothing"])
def test_other_paths_are_not_deprecated(client, path):
    assert _sent(client.get(path)) == dict.fromkeys(HEADERS)


def test_v1_has_its_own_document(client):
    document = client.get("/v1/openapi.json").json()
    assert "deprecated" in document["info"]["title"].lower()
    assert "will be switched off on 30 January 2027" in document["info"]["title"]
    assert "/api/v2" in document["info"]["description"]
    assert document["paths"]
    assert all(path.startswith("/api/v1/") for path in document["paths"])
    assert all(o["deprecated"] for path in document["paths"].values() for o in path.values())


def test_v1_has_its_own_documentation_page(client):
    page = client.get("/v1/docs")
    assert page.status_code == 200
    assert "/v1/openapi.json" in page.text


def test_v1_health_reports_the_running_version(client):
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert client.get("/api/v1/health").json() == {
        "status": "ok", "service": "oec-tariff-service", "version": version,
    }  # fmt: skip


@pytest.mark.parametrize(("version", "other"), [("v1", "v2"), ("v2", "v1")])
def test_the_versions_import_nothing_from_each_other(version, other):
    """Removing v1 is then a deletion."""
    files = [*(ROOT / "app" / version).rglob("*.py")]
    assert files
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [alias.name for alias in node.names] if isinstance(node, ast.Import)
                else [node.module or ""] if isinstance(node, ast.ImportFrom)
                else []
            )
            assert not [n for n in names if other in n.split(".")], path


def test_the_successor_link_opens(seed_client):
    link = seed_client.get("/api/v1/health").headers["link"]
    assert seed_client.get(link[1 : link.index(">")]).status_code == 200


def test_the_tests_leave_the_built_database_alone():
    """Each v1 test drops every table of `engine`, whichever folder's tests run first."""
    assert not Path(engine.url.database).is_relative_to(DATA_DIR)
