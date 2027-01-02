"""The API docs carry every field and endpoint description (#117), in "in effect" wording (#144)."""

import json
from pathlib import Path

from app.main import app

ROOT = Path(__file__).resolve().parent.parent


def test_every_response_field_has_a_description():
    schemas = app.openapi()["components"]["schemas"]
    missing = [
        f"{name}.{field}"
        for name, schema in schemas.items()
        if not name.startswith(("HTTPValidationError", "ValidationError"))
        for field, spec in schema.get("properties", {}).items()
        if not spec.get("description")
    ]
    assert missing == []


def test_every_endpoint_has_a_description():
    paths = app.openapi()["paths"]
    missing = [
        f"{method.upper()} {path}"
        for path, ops in paths.items()
        for method, op in ops.items()
        if not op.get("description")
    ]
    assert missing == []


def test_the_api_docs_say_in_effect_not_in_force():
    spec = app.openapi()
    text = json.dumps(spec).lower()
    assert "in " + "force" not in text
    assert "in" + "force" not in text
    assert {"ExportInEffect", "DemandChargeInEffect"} <= spec["components"]["schemas"].keys()


def test_the_readme_says_in_effect_not_in_force():
    assert "in " + "force" not in (ROOT / "README.md").read_text().lower()


def test_every_response_schema_describes_its_entity():
    schemas = app.openapi()["components"]["schemas"]
    missing = [
        name
        for name, schema in schemas.items()
        if name not in ("HTTPValidationError", "ValidationError")
        and not schema.get("description")
    ]
    assert missing == []
