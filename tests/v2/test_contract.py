"""docs/spec/openapi.yaml is the authority: what is generated from it, and how it is written."""

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from scripts import contract

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / "docs" / "spec" / "openapi.yaml").read_text(encoding="utf-8"))
SCHEMAS = SPEC["components"]["schemas"]
VALUE_LINE = re.compile(r"^- `([^`]+)`: \S", re.M)


def _resolve(node: dict) -> dict:
    while "$ref" in node:
        target = SPEC
        for key in node["$ref"].removeprefix("#/").split("/"):
            target = target[key]
        node = target
    return node


def _objects():
    """Every part of a schema that declares properties, with the schema's name."""
    for name, schema in SCHEMAS.items():
        for part in [schema, *schema.get("allOf", [])]:
            if "properties" in part:
                yield name, part


def _examples():
    """(label, schema, value) for every parameter and response example."""
    for path, methods in SPEC["paths"].items():
        for method, operation in methods.items():
            for parameter in map(_resolve, operation.get("parameters", [])):
                yield f"{path} {parameter['name']}", parameter["schema"], parameter["example"]
            for status, response in operation["responses"].items():
                body = _resolve(response)["content"]["application/json"]
                yield f"{path} {status}", body["schema"], body["example"]


def test_examples_are_on_the_endpoints_only():
    """One for each response, so the viewer shows it with no list to pick from."""
    assert "examples" not in str(SPEC["paths"]) + str(SPEC["components"]["responses"])
    for name, schema in SCHEMAS.items():
        assert not {"example", "examples"} & schema.keys(), name


def test_generated_files_are_current():
    for path, text in contract.generate().items():
        assert path.read_text(encoding="utf-8") == text, f"{path} is stale: {contract.COMMAND}"


def test_generated_files_say_not_to_edit_them():
    generated = contract.generate()
    assert "do not edit" in generated[contract.MODELS].splitlines()[0].lower()


def test_check_names_a_stale_file(tmp_path, monkeypatch, capsys):
    stale = tmp_path / "openapi.json"
    stale.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(contract, "generate", lambda: {stale: '{"openapi": "3.1.0"}'})
    assert contract.main(["--check"]) == 1
    assert str(stale) in capsys.readouterr().out
    assert stale.read_text(encoding="utf-8") == "{}", "--check must not write"
    assert contract.main([]) == 0
    assert contract.main(["--check"]) == 0


def test_contract_version_is_the_release():
    assert SPEC["info"]["version"] == (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def test_every_enum_value_is_explained():
    enums = {name: schema for name, schema in SCHEMAS.items() if "enum" in schema}
    assert len(enums) == 14
    for name, schema in enums.items():
        assert VALUE_LINE.findall(schema["description"]) == schema["enum"], name


def test_every_schema_and_field_has_a_description():
    for name, schema in SCHEMAS.items():
        assert schema.get("description"), name
    for name, part in _objects():
        for field, schema in part["properties"].items():
            assert schema.get("description"), f"{name}.{field}"


def test_every_field_is_required():
    for name, part in _objects():
        assert set(part["required"]) == set(part["properties"]), name


def test_a_field_with_fixed_values_is_an_enum():
    for name, part in _objects():
        for field, schema in part["properties"].items():
            assert "enum" not in schema, f"{name}.{field} lists its values inline"
            assert len(VALUE_LINE.findall(schema["description"])) < 2, f"{name}.{field}"


@pytest.mark.parametrize(
    ("label", "schema", "value"), [pytest.param(*e, id=e[0]) for e in _examples()]
)
def test_every_example_is_valid(label, schema, value):
    import jsonschema_rs

    document = {**schema, "components": SPEC["components"]}
    validator = jsonschema_rs.Draft202012Validator(document, validate_formats=True)
    assert [e.message for e in validator.iter_errors(value)] == []


def test_models_refuse_unknown_keys():
    from app.v2.generated.models import ExportAllowance

    ExportAllowance(kwh=730, per="quarter", rollover="none")
    with pytest.raises(ValidationError, match="extra"):
        ExportAllowance(kwh=730, per="quarter", rollover="none", kw=1)


def test_models_read_the_examples_and_write_them_back():
    """A model that renamed or dropped a field would still be 'generated'."""
    from app.v2.generated import models

    for label, schema, value in _examples():
        items = schema.get("items", schema)
        if "$ref" not in items:
            continue
        model = getattr(models, items["$ref"].rsplit("/", 1)[1])
        for entry in value if "items" in schema else [value]:
            dumped = model.model_validate(entry).model_dump(mode="json", by_alias=True)
            assert dumped.keys() == entry.keys(), label


def test_the_service_imports_no_yaml_or_generator():
    code = (
        "import sys, handler, app.v2.generated.models;"
        "print(sorted({'yaml', 'datamodel_code_generator', 'scripts'} & set(sys.modules)))"
    )
    run = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert run.stdout.strip() == "[]", run.stderr


def test_months_are_plain_integers():
    """A wrapper class per month would make `1 in months` false without an error."""
    from app.v2.generated.models import PriceWindow

    window = {"start": None, "end": None, "days": "all", "public_holidays": None}
    assert 11 in PriceWindow(**window, months=[11, 12]).months
    with pytest.raises(ValidationError):
        PriceWindow(**window, months=[13])


def test_every_model_is_in_one_group():
    """The documentation page heads the first model of each run of one `x-group`."""
    groups = [schema.get("x-group") for schema in SCHEMAS.values()]
    assert all(groups)
    runs = [group for i, group in enumerate(groups) if i == 0 or groups[i - 1] != group]
    assert len(runs) == len(set(runs)) == 6


def test_every_model_link_names_a_model():
    links = re.findall(r"\[(\w+)\]\(#model-(\w+)\)", str(SPEC))
    assert links
    assert {(text, name) for text, name in links if text != name or name not in SCHEMAS} == set()
