"""Build the databases from the seed files.

Usage: python seed/build_db.py [--check [--github]]

Creates data/v2.db from seed/*.json, and data/v1.db from the frozen seed/v1/. A wrong seed, or a
build that fails, keeps the database already there. With --check, lists every seed error and
writes nothing; --github adds annotations and a job summary table (#66).
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import V2_DB_PATH
from app.v2 import store
from seed.check import Seed, SeedError, check_seed, load_seed_files, read_seed
from seed.v1 import build_db as v1


def _read(files: list[dict]) -> Seed:
    """The checked seed, or ValueError listing every seed error."""
    seed = read_seed(files)
    if seed.errors:
        # Each on one line, so text from a seed file cannot start a workflow command.
        raise ValueError("\n".join(" ".join(str(e).split()) for e in seed.errors))
    return seed


def build_v2(path: Path, files: list[dict]) -> None:
    """Build the v2 database, or raise ValueError listing every seed error."""
    _store(path, _read(files))


def _store(path: Path, seed: Seed) -> None:
    store.build(path, seed.dnsps.values(), seed.tariffs)
    print(f"Built {path}: {len(seed.dnsps)} distributors, {len(seed.tariffs)} tariff versions")


def _escape(value: str, *, prop: bool = False) -> str:
    """Escape a GitHub workflow command value."""
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return value.replace(":", "%3A").replace(",", "%2C") if prop else value


def _cell(value: str) -> str:
    return " ".join(value.split()).replace("|", "\\|")


def _count(errors: list[SeedError]) -> str:
    return f"{len(errors)} error" + ("" if len(errors) == 1 else "s")


def report_github(errors: list[SeedError]) -> None:
    """Print one ::error annotation per error and add a table to the job summary."""
    rows = []
    for error in errors:
        tariff = f"{error.dnsp}/{error.code}" if error.code else (error.dnsp or "")
        message = f"{error.field}: {error.message}" if error.field else error.message
        print(
            f"::error file={_escape(f'seed/{error.file}', prop=True)},"
            f"title={_escape(tariff or 'seed', prop=True)}::{_escape(message)}"
        )
        cells = (error.file, tariff, error.field or "", error.message)
        rows.append("| " + " | ".join(map(_cell, cells)) + " |\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"### Seed check: {_count(errors)}\n\n")
            out.write("| File | Tariff | Field | Error |\n|---|---|---|---|\n")
            out.writelines(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="list every seed error; no build")
    parser.add_argument("--github", action="store_true", help="GitHub annotations and summary")
    parser.add_argument("--seed-dir", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not args.check:
        seed = _read(load_seed_files())  # A wrong seed stops here, before either is written.
        V2_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        # Both are built before either is put in place.
        with tempfile.TemporaryDirectory(dir=V2_DB_PATH.parent, prefix="build-") as folder:
            new_v1, new_v2 = Path(folder, "v1.db"), Path(folder, "v2.db")
            v1.build_database(new_v1)
            _store(new_v2, seed)
            os.replace(new_v1, v1.DB_PATH)
            os.replace(new_v2, V2_DB_PATH)
        return 0
    errors = check_seed(load_seed_files(args.seed_dir))
    for error in errors:
        # On one line, so text from a seed file cannot start a workflow command.
        print(" ".join(str(error).split()))
    if args.github and errors:
        report_github(errors)
    print(f"Seed check: {_count(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
