"""The API docs carry every field and endpoint description (#117)."""

from app.main import app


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
