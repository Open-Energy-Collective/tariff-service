"""Generate the v2 models, enums and served document from docs/spec/openapi.yaml.

Usage: python -m scripts.contract [--check]

The contract is the authority for /api/v2 and is written by hand. The files in
app/v2/generated/ come from it and are committed, so the service itself needs neither this
script nor YAML. --check writes nothing and fails when a generated file is out of date.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "docs" / "spec" / "openapi.yaml"
GENERATED = ROOT / "app" / "v2" / "generated"
MODELS = GENERATED / "models.py"
DOCUMENT = GENERATED / "openapi.json"
COMMAND = "python -m scripts.contract"

HEADER = f"# Generated from docs/spec/openapi.yaml by `{COMMAND}`. Do not edit.\n# ruff: noqa\n"
OPTIONS = (
    "--input-file-type", "openapi",
    "--output-model-type", "pydantic_v2.BaseModel",
    "--target-python-version", "3.12",
    "--extra-fields", "forbid",
    "--enum-field-as-literal", "none",
    "--field-constraints",
    "--use-annotated",
    "--strict-nullable",
    "--use-standard-collections",
    "--use-union-operator",
    "--use-schema-description",
    "--use-field-description",
    "--disable-timestamp",
    "--formatters", "builtin",
)  # fmt: skip

# A constrained list item is generated as a class around the value. An alias keeps the
# constraint and leaves the value an int.
ITEM_CLASS = re.compile(r"class (\w+)\(RootModel\[\w+\]\):\n    root: (Annotated\[.+\])\n")


def _models() -> str:
    # Written outside the repo, so the generator reads none of its settings.
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "models.py"
        run = subprocess.run(
            [sys.executable, "-m", "datamodel_code_generator",
             "--input", str(CONTRACT), "--output", str(out), *OPTIONS],
            capture_output=True, text=True, cwd=folder,
        )  # fmt: skip
        if run.returncode:
            raise RuntimeError(f"datamodel-code-generator failed:\n{run.stderr}")
        text = out.read_text(encoding="utf-8")
    body = ITEM_CLASS.sub(r"\1 = \2\n", text[text.index("from __future__"):])
    body = body.replace(", RootModel\n", "\n")
    return HEADER + "\n" + body


def _document() -> str:
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    return json.dumps(contract, indent=2, ensure_ascii=False) + "\n"


def generate() -> dict[Path, str]:
    """Each generated file and the text it should hold."""
    return {MODELS: _models(), DOCUMENT: _document()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail on an out of date file")
    check = parser.parse_args(argv).check
    stale = [
        (path, text) for path, text in generate().items()
        if not path.exists() or path.read_text(encoding="utf-8") != text
    ]
    for path, text in stale:
        if check:
            print(f"Out of date: {path}. Run `{COMMAND}`.")
        else:
            path.write_text(text, encoding="utf-8")
            print(f"Wrote {path}")
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
