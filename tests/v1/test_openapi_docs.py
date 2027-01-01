"""The API docs carry every field and endpoint description (#117), in "in effect" wording (#144)."""

import json
from pathlib import Path

from app.v1.wiring import document

ROOT = Path(__file__).resolve().parents[2]


def test_every_response_field_has_a_description():
    schemas = document()["components"]["schemas"]
    missing = [
        f"{name}.{field}"
        for name, schema in schemas.items()
        if not name.startswith(("HTTPValidationError", "ValidationError"))
        for field, spec in schema.get("properties", {}).items()
        if not spec.get("description")
    ]
    assert missing == []


def test_every_endpoint_has_a_description():
    paths = document()["paths"]
    missing = [
        f"{method.upper()} {path}"
        for path, ops in paths.items()
        for method, op in ops.items()
        if not op.get("description")
    ]
    assert missing == []


def test_the_api_docs_say_in_effect_not_in_force():
    spec = document()
    text = json.dumps(spec).lower()
    assert "in " + "force" not in text
    assert "in" + "force" not in text
    assert {"ExportInEffect", "DemandChargeInEffect"} <= spec["components"]["schemas"].keys()


def test_the_readme_says_in_effect_not_in_force():
    assert "in " + "force" not in (ROOT / "README.md").read_text().lower()


def test_every_response_schema_describes_its_entity():
    schemas = document()["components"]["schemas"]
    missing = [
        name
        for name, schema in schemas.items()
        if name not in ("HTTPValidationError", "ValidationError")
        and not schema.get("description")
    ]
    assert missing == []


def test_window_times_are_described_on_the_tariffs_clock():
    """Sixteen tariffs are written in standard time all year, so not in local time (#149)."""
    schemas = document()["components"]["schemas"]
    for name, fields in {
        "TariffRateResponse": ("start_time", "end_time"),
        "TariffDemandResponse": ("window_start", "window_end"),
        "DnspDemandMethodology": ("window",),
    }.items():
        for field in fields:
            description = schemas[name]["properties"][field]["description"]
            assert "tariff clock" in description, f"{name}.{field}"
            assert "local time" not in description, f"{name}.{field}"


def test_the_rate_limit_is_described_as_it_is_counted():
    """Each path has its own count (#150)."""
    description = document()["info"]["description"]
    assert "across all endpoints" not in description
    assert "for each path" in description
