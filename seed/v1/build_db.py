"""Build the frozen /api/v1 database from its copy of the 0.14.0 seed (#152).

seed/build_db.py runs this with the v2 build, so nobody needs to run it alone.

Reads all JSON files in seed/v1/ and creates data/v1.db. With --check, lists every
seed error and writes nothing; --github adds annotations and a job summary table (#66).
"""

import argparse
import json
import os
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import V1_DB_PATH as DB_PATH
from app.v1.database import Base
from app.v1.models.tariff import Dnsp, Tariff, TariffDemandCharge, TariffExport, TariffRate
from app.v1.services.public_holidays import is_known_state

SEED_DIR = Path(__file__).resolve().parent
TIME_BASES = ("local", "standard")
DAY_TYPES = ("all", "weekdays", "weekends")
PUBLIC_HOLIDAY_TREATMENTS = ("included", "excluded", "calendar")
MEASUREMENT_METHODS = ("30min_avg", "30min_max", "monthly_peak", "daily_window_avg")
RATE_PERIODS = (
    "peak",
    "shoulder",
    "off_peak",
    "anytime",
    "controlled_load",
    "solar_soak",
    "saver",
    "solar_sponge",
    "block_1",
    "block_2",
)
# Fields every row of one charge (same period and months) must agree on.
CHARGE_GROUP_FIELDS = ("rate", "unit", "measurement_method", "peak_period", "billed_months")
TARIFF_CLASSES = ("residential", "business", "large")

# `_file` and `_error` are set by load_seed_files.
TOP_LEVEL_KEYS = {"metadata", "dnsps", "tariffs", "_file", "_error"}
DNSP_KEYS = {"code", "name", "state", "timezone"}

# The keys populate() maps to a column. A key in no list fails the build (#82, #99).
TARIFF_KEYS = {
    "dnsp",
    "code",
    "name",
    "tariff_type",
    "tariff_class",
    "closed_to_new_customers",
    "effective_from",
    "effective_to",
    "time_basis",
    "prices_expected_until",
    "daily_supply_charge",
    "source_url",
    "last_verified",
    "verified_by",
    "rates",
    "demand_charges",
    "exports",
}
# Seed-only: kept in the seed, never stored.
SEED_ONLY_TARIFF_KEYS = {"notes"}
ROW_KEYS = {
    "rates": {
        "period_name",
        "rate",
        "start_time",
        "end_time",
        "days",
        "public_holidays",
        "season",
        "season_months",
    },
    "demand_charges": {
        "period",
        "rate",
        "unit",
        "start",
        "end",
        "days",
        "public_holidays",
        "months",
        "billed_months",
        "measurement_method",
        "peak_period",
    },
    "exports": {
        "credit_rate",
        "credit_window_start",
        "credit_window_end",
        "credit_season_months",
        "charge_rate",
        "charge_window_start",
        "charge_window_end",
        "charge_season_months",
        "free_threshold_kwh",
        "free_threshold_period",
        "free_threshold_rollover",
        "days",
        "public_holidays",
    },
}

# The keys populate() reads from every row, which no other check reports when absent (#99).
REQUIRED_ROW_KEYS = {
    "rates": ("rate", "start_time", "end_time"),
    "demand_charges": ("period", "rate", "unit", "start", "end", "peak_period"),
}


@dataclass(frozen=True)
class SeedError:
    """One seed problem: the file, tariff and field it is in, and what is wrong (#66)."""

    file: str
    dnsp: str | None
    code: str | None
    field: str | None
    message: str


def _fail(
    errors: list[SeedError] | None,
    data: dict,
    message: str,
    *,
    dnsp: str | None = None,
    code: str | None = None,
    field: str | None = None,
) -> None:
    """Raise ValueError, or add the error to `errors` when collecting."""
    if errors is None:
        raise ValueError(message)
    errors.append(SeedError(data.get("_file", "seed"), dnsp, code, field, message))


def load_seed_files(seed_dir: Path | None = None) -> list[dict]:
    """Load all JSON seed files, each marked with its file name in `_file`."""
    data = []
    for f in sorted((seed_dir or SEED_DIR).glob("*.json")):
        print(f"  Loading {f.name}")
        try:
            with open(f) as fp:
                data.append(json.load(fp))
        except json.JSONDecodeError as error:
            data.append({"_error": f"not valid JSON: {error}"})
        data[-1]["_file"] = f.name
    return data


def validate_seed_keys(seed_files: list[dict], errors: list[SeedError] | None = None) -> None:
    """Report each key, at any level of a seed file, that populate() does not map."""
    for data in seed_files:
        for key in sorted(data.keys() - TOP_LEVEL_KEYS):
            _fail(errors, data, f"unknown top-level key {key!r}", field=key)
        for dnsp in data.get("dnsps", []):
            for key in sorted(dnsp.keys() - DNSP_KEYS):
                _fail(errors, data, f"{dnsp.get('code')}: unknown dnsp key {key!r}",
                      dnsp=dnsp.get("code"), field=key)
        for tariff in data.get("tariffs", []):
            dnsp, code = tariff.get("dnsp"), tariff.get("code")
            name = f"{dnsp}/{code}"
            for key in sorted(tariff.keys() - TARIFF_KEYS - SEED_ONLY_TARIFF_KEYS):
                _fail(errors, data, f"{name}: unknown tariff key {key!r}",
                      dnsp=dnsp, code=code, field=key)
            for section, keys in ROW_KEYS.items():
                for row in tariff.get(section) or []:
                    for key in sorted(row.keys() - keys):
                        _fail(errors, data, f"{name}: unknown {section} key {key!r}",
                              dnsp=dnsp, code=code, field=key)


def _versions(seed_files: list[dict]) -> dict[tuple[str, str], list[tuple[dict, dict]]]:
    """Each tariff's (file data, version row) pairs, by start date."""
    versions: dict[tuple[str, str], list[tuple[dict, dict]]] = defaultdict(list)
    for data in seed_files:
        for tariff in data.get("tariffs", []):
            versions[(tariff["dnsp"], tariff["code"])].append((data, tariff))
    for rows in versions.values():
        rows.sort(key=lambda pair: pair[1]["effective_from"])
    return versions


def fill_version_ends(seed_files: list[dict]) -> None:
    """Set each omitted or null end date to the next version's start (#67).

    A new version is then one entry: the version before it ends where it begins. An end given
    explicitly is left for validate_tariff_versions to check.
    """
    for rows in _versions(seed_files).values():
        for (_, row), (_, following) in zip(rows, rows[1:]):
            later = following["effective_from"] > row["effective_from"]
            if row.get("effective_to") is None and later:
                row["effective_to"] = following["effective_from"]


def validate_tariff_versions(
    seed_files: list[dict], errors: list[SeedError] | None = None
) -> None:
    """Report each version that does not end on the date the next one starts.

    A tariff's last version must have no end date, so prices never expire by accident
    while new versions are loaded by hand.
    """
    for (dnsp, code), rows in _versions(seed_files).items():
        for (data, row), following in zip(rows, [*(r for _, r in rows[1:]), None]):
            start, end = row["effective_from"], row.get("effective_to")

            def fail(message: str, data=data, dnsp=dnsp, code=code) -> None:
                _fail(errors, data, f"{dnsp}/{code}: {message}",
                      dnsp=dnsp, code=code, field="effective_to")

            if end is not None and end <= start:
                fail(f"version from {start} ends on {end}")
            elif following is None and end is not None:
                fail(f"last version from {start} has end date {end}")
            elif following is not None and end != following["effective_from"]:
                fail(
                    f"version from {start} must end on "
                    f"{following['effective_from']}, the next version's start, not {end}"
                )


def validate_tariff_fields(
    seed_files: list[dict], errors: list[SeedError] | None = None
) -> None:
    """Report each tariff class, time basis, window, unit or name that is not usable."""
    for data in seed_files:
        for dnsp in data.get("dnsps", []):
            if not is_known_state(dnsp["state"]):
                _fail(errors, data, f"{dnsp['code']}: unknown state {dnsp['state']!r}",
                      dnsp=dnsp["code"], field="state")
        for tariff in data.get("tariffs", []):
            name = f"{tariff['dnsp']}/{tariff['code']}"

            def fail(field: str, message: str, data=data, tariff=tariff, name=name) -> None:
                _fail(errors, data, f"{name}: {message}",
                      dnsp=tariff["dnsp"], code=tariff["code"], field=field)

            if tariff.get("tariff_class") not in TARIFF_CLASSES:
                fail("tariff_class", f"tariff_class must be one of {TARIFF_CLASSES}")
            if tariff.get("time_basis") not in TIME_BASES:
                fail("time_basis", f"time_basis must be one of {TIME_BASES}")

            charges = tariff.get("demand_charges", [])
            exports = tariff.get("exports", [])
            for row in [*tariff.get("rates", []), *charges, *exports]:
                days = row.get("days", "all")
                if days not in DAY_TYPES:
                    fail("days", f"unrecognised days value {days!r}")
                treatment = row.get("public_holidays")
                if days != "all" and treatment not in PUBLIC_HOLIDAY_TREATMENTS:
                    fail(
                        "public_holidays",
                        f"a {days} window needs public_holidays, one of "
                        f"{PUBLIC_HOLIDAY_TREATMENTS}",
                    )
                elif treatment is not None and treatment not in PUBLIC_HOLIDAY_TREATMENTS:
                    fail(
                        "public_holidays",
                        f"public_holidays must be one of {PUBLIC_HOLIDAY_TREATMENTS}",
                    )

            for rate in tariff.get("rates", []):
                if rate.get("period_name") not in RATE_PERIODS:
                    fail("period_name", f"rate period must be one of {RATE_PERIODS}")
            for charge in charges:
                if charge.get("measurement_method") not in MEASUREMENT_METHODS:
                    fail(
                        "measurement_method",
                        f"measurement_method must be one of {MEASUREMENT_METHODS}",
                    )

            units = {charge.get("unit") for charge in charges}
            if len(units) > 1:
                fail("unit", f"demand charges mix units {sorted(map(str, units))}")

            if len(exports) > 1:
                # current-rate and its allowance terms describe one row.
                fail("exports", "more than one exports row")
            for export in exports:
                if (
                    export.get("free_threshold_kwh") is not None
                    and export.get("free_threshold_period") is None
                ):
                    fail("free_threshold_period", "free threshold has no free_threshold_period")
                if export.get("credit_rate") is None and export.get("charge_rate") is None:
                    # Also an export written in the shape of "rates" (2026-08-10).
                    fail("credit_rate", "export has neither credit_rate nor charge_rate")
                    continue
                ends = {
                    kind: [
                        end for end in ("start", "end")
                        if export.get(f"{kind}_window_{end}") is not None
                    ]
                    for kind in ("credit", "charge")
                }
                half = [kind for kind, given in ends.items() if len(given) == 1]
                for kind in half:
                    omitted = "end" if ends[kind] == ["start"] else "start"
                    fail(f"{kind}_window_{omitted}", f"export {kind} window has no {omitted}")
                if half or export.get("credit_rate") is None or export.get("charge_rate") is None:
                    continue
                # A rate with no window is in effect all day, so beside the other it overlaps.
                bare = [kind for kind, given in ends.items() if not given]
                if len(bare) == 2:
                    fail("exports", "export credit and charge both have no window")
                elif bare:
                    other = "charge" if bare == ["credit"] else "credit"
                    fail(
                        f"{bare[0]}_window_start",
                        f"export {bare[0]} has no window beside a windowed {other}",
                    )


def validate_charge_groups(
    seed_files: list[dict], errors: list[SeedError] | None = None
) -> None:
    """Report demand charge rows that disagree, and charges not billed in full.

    Rows of one tariff version with equal period and months are one charge. A
    `billed_months` list holds months 1 to 12 only, among them every month of `months`,
    null being all twelve.
    """
    for data in seed_files:
        for tariff in data.get("tariffs", []):
            name = f"{tariff['dnsp']}/{tariff['code']}"

            def fail(field: str, message: str, data=data, tariff=tariff, name=name) -> None:
                _fail(errors, data, f"{name}: {message}",
                      dnsp=tariff["dnsp"], code=tariff["code"], field=field)

            firsts: dict[tuple, dict] = {}
            for charge in tariff.get("demand_charges", []):
                key = (charge["period"], tuple(charge.get("months") or ()))
                first = firsts.setdefault(key, charge)
                for field in CHARGE_GROUP_FIELDS:
                    if charge.get(field) != first.get(field):
                        fail(field, f"demand charge {charge['period']} rows differ in {field}")
                billed = charge.get("billed_months")
                if any(type(m) is not int or not 1 <= m <= 12 for m in billed or ()):
                    fail(
                        "billed_months",
                        f"demand charge {charge['period']} billed_months must hold "
                        "months 1 to 12",
                    )
                    continue
                unbilled = set(charge.get("months") or range(1, 13)) - set(billed or ())
                if billed and unbilled:
                    fail(
                        "billed_months",
                        f"demand charge {charge['period']} billed_months omits "
                        f"months {sorted(unbilled)}",
                    )


def checkable(seed_files: list[dict], errors: list[SeedError]) -> list[dict]:
    """Report each file that did not parse, each key populate() reads that is missing, and
    each tariff of an undeclared DNSP (#99). Return the seed without the DNSPs, tariffs and
    demand charges the other checks cannot read, so the rest is still checked.
    """
    codes = [dnsp.get("code") for data in seed_files for dnsp in data.get("dnsps", [])]
    declared = {code for code in codes if isinstance(code, str)}
    kept = []
    for data in seed_files:
        if "_error" in data:
            _fail(errors, data, data["_error"])
            continue
        dnsps = []
        for dnsp in data.get("dnsps", []):
            missing = [k for k in sorted(DNSP_KEYS) if not isinstance(dnsp.get(k), str)]
            for key in missing:
                _fail(errors, data, f"dnsp {dnsp.get('code')}: missing {key}",
                      dnsp=dnsp.get("code"), field=key)
            if not {"code", "state"} & set(missing):
                dnsps.append(dnsp)
        tariffs = []
        for tariff in data.get("tariffs", []):
            dnsp, code = tariff.get("dnsp"), tariff.get("code")
            missing = [
                k for k in ("dnsp", "code", "effective_from", "name", "tariff_type")
                if not isinstance(tariff.get(k), str)
            ]
            for key in missing:
                _fail(errors, data, f"{dnsp}/{code}: missing {key}",
                      dnsp=dnsp, code=code, field=key)
            if isinstance(dnsp, str) and dnsp not in declared:
                _fail(errors, data, f"{dnsp}/{code}: dnsp {dnsp!r} is not declared in any file",
                      dnsp=dnsp, code=code, field="dnsp")
            for section, keys in REQUIRED_ROW_KEYS.items():
                for number, row in enumerate(tariff.get(section) or [], start=1):
                    for key in keys:
                        value = row.get(key)
                        # A period that is not text leaves the row out of the checks below.
                        if value is None or (key == "period" and not isinstance(value, str)):
                            _fail(errors, data,
                                  f"{dnsp}/{code}: {section} entry {number} missing {key}",
                                  dnsp=dnsp, code=code, field=key)
            charges = tariff.get("demand_charges") or []
            unnamed = [c for c in charges if not isinstance(c.get("period"), str)]
            if {"dnsp", "code", "effective_from"} & set(missing):
                continue
            if unnamed:
                # A copy: the build never runs with errors, so the seed row stays as written.
                tariff = tariff | {"demand_charges": [c for c in charges if c not in unnamed]}
            tariffs.append(tariff)
        kept.append(data | {"dnsps": dnsps, "tariffs": tariffs})
    return kept


def check_seed(seed_files: list[dict]) -> list[SeedError]:
    """Every seed error, after the omitted end dates are filled (#66, #67).

    A file that does not parse, or a row missing a key the checks read, is reported and left
    out of the later checks; every other row is still checked (#120).
    """
    errors: list[SeedError] = []
    validate_seed_keys(seed_files, errors=errors)
    seed_files = checkable(seed_files, errors)
    fill_version_ends(seed_files)
    validate_tariff_versions(seed_files, errors=errors)
    validate_tariff_fields(seed_files, errors=errors)
    validate_charge_groups(seed_files, errors=errors)
    return errors


def raise_seed_errors(seed_files: list[dict]) -> None:
    """Raise one ValueError listing every seed error, if there is any."""
    errors = check_seed(seed_files)
    if errors:
        raise ValueError("\n".join(_line(f"{error.file}: {error.message}") for error in errors))


def populate(session: Session, seed_files: list[dict]) -> None:
    """Add every DNSP, tariff, rate, demand charge and export in seed_files, then commit."""
    raise_seed_errors(seed_files)
    dnsp_map: dict[str, Dnsp] = {}

    for data in seed_files:
        # Create DNSPs
        for dnsp_data in data.get("dnsps", []):
            if dnsp_data["code"] not in dnsp_map:
                dnsp = Dnsp(
                    code=dnsp_data["code"],
                    name=dnsp_data["name"],
                    state=dnsp_data["state"],
                    timezone=dnsp_data["timezone"],
                )
                session.add(dnsp)
                session.flush()
                dnsp_map[dnsp_data["code"]] = dnsp
                print(_line(f"+ DNSP: {dnsp.name} ({dnsp.code})"))

        # Create Tariffs
        for tariff_data in data.get("tariffs", []):
            dnsp = dnsp_map[tariff_data["dnsp"]]
            tariff = Tariff(
                dnsp_id=dnsp.id,
                code=tariff_data["code"],
                name=tariff_data["name"],
                tariff_type=tariff_data["tariff_type"],
                tariff_class=tariff_data["tariff_class"],
                closed_to_new_customers=tariff_data.get("closed_to_new_customers", False),
                effective_from=tariff_data["effective_from"],
                effective_to=tariff_data.get("effective_to"),
                time_basis=tariff_data["time_basis"],
                prices_expected_until=tariff_data.get("prices_expected_until"),
                daily_supply_charge=tariff_data.get("daily_supply_charge"),
                source_url=tariff_data.get("source_url"),
                last_verified=tariff_data.get("last_verified"),
                verified_by=tariff_data.get("verified_by"),
            )
            session.add(tariff)
            session.flush()

            # Demand charges
            for charge_data in tariff_data.get("demand_charges", []):
                charge = TariffDemandCharge(
                    tariff_id=tariff.id,
                    period=charge_data["period"],
                    rate=charge_data["rate"],
                    unit=charge_data["unit"],
                    start=charge_data["start"],
                    end=charge_data["end"],
                    days=charge_data.get("days", "all"),
                    public_holidays=charge_data.get("public_holidays"),
                    months=json.dumps(charge_data["months"]) if charge_data.get("months") else None,
                    billed_months=(
                        json.dumps(charge_data["billed_months"])
                        if charge_data.get("billed_months")
                        else None
                    ),
                    measurement_method=charge_data["measurement_method"],
                    peak_period=charge_data["peak_period"],
                )
                session.add(charge)

            # Rates
            for rate_data in tariff_data.get("rates", []):
                rate = TariffRate(
                    tariff_id=tariff.id,
                    period_name=rate_data["period_name"],
                    rate=rate_data["rate"],
                    start_time=rate_data["start_time"],
                    end_time=rate_data["end_time"],
                    days=rate_data.get("days", "all"),
                    public_holidays=rate_data.get("public_holidays"),
                    season=rate_data.get("season", "all"),
                    season_months=(
                        json.dumps(rate_data["season_months"])
                        if rate_data.get("season_months")
                        else None
                    ),
                )
                session.add(rate)

            # Exports
            for export_data in tariff_data.get("exports", []):
                export = TariffExport(
                    tariff_id=tariff.id,
                    credit_rate=export_data.get("credit_rate"),
                    credit_window_start=export_data.get("credit_window_start"),
                    credit_window_end=export_data.get("credit_window_end"),
                    credit_season_months=(
                        json.dumps(export_data["credit_season_months"])
                        if export_data.get("credit_season_months")
                        else None
                    ),
                    charge_rate=export_data.get("charge_rate"),
                    charge_window_start=export_data.get("charge_window_start"),
                    charge_window_end=export_data.get("charge_window_end"),
                    charge_season_months=(
                        json.dumps(export_data["charge_season_months"])
                        if export_data.get("charge_season_months")
                        else None
                    ),
                    free_threshold_kwh=export_data.get("free_threshold_kwh"),
                    free_threshold_period=export_data.get("free_threshold_period"),
                    free_threshold_rollover=export_data.get("free_threshold_rollover"),
                    days=export_data.get("days", "all"),
                    public_holidays=export_data.get("public_holidays"),
                )
                session.add(export)

            print(_line(f"+ Tariff: {tariff.code} ({tariff.name})"))

    session.commit()


def build_database(path: Path | None = None) -> None:
    """Create the SQLite database from seed data, at DB_PATH unless given a path."""
    path = path or DB_PATH
    # Load and check the seed first: a failed build keeps the existing database
    seed_files = load_seed_files()
    raise_seed_errors(seed_files)

    # Build beside the old database, then replace it: a build that fails part way leaves it
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(handle)
    engine = create_engine(f"sqlite:///{name}")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            populate(session, seed_files)
        engine.dispose()
        os.chmod(name, 0o644)
        os.replace(name, path)
    except BaseException:
        engine.dispose()
        os.unlink(name)
        raise
    print(f"\n✓ Database built: {path} ({path.stat().st_size} bytes)")


def _line(text: object) -> str:
    """On one line, so text from a seed file cannot start a workflow command."""
    return " ".join(str(text).split())


def _escape(value: str, *, prop: bool = False) -> str:
    """Escape a GitHub workflow command value."""
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return value.replace(":", "%3A").replace(",", "%2C") if prop else value


def report_github(errors: list[SeedError]) -> None:
    """Print one ::error annotation per error and add a table to the job summary."""
    for error in errors:
        title = f"{error.dnsp}/{error.code}" if error.code else (error.dnsp or "seed")
        print(
            f"::error file={_escape(f'seed/v1/{error.file}', prop=True)},"
            f"title={_escape(title, prop=True)}::{_escape(error.message)}"
        )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as out:
            out.write(f"### Seed check: {_count(errors)}\n\n")
            out.write("| File | Tariff | Field | Error |\n|---|---|---|---|\n")
            for error in errors:
                tariff = f"{error.dnsp}/{error.code}" if error.code else (error.dnsp or "")
                cells = [error.file, tariff, error.field or "", error.message]
                out.write("| " + " | ".join(_cell(c) for c in cells) + " |\n")


def _cell(value: str) -> str:
    return " ".join(value.split()).replace("|", "\\|")


def _count(errors: list[SeedError]) -> str:
    return f"{len(errors)} error" + ("" if len(errors) == 1 else "s")


def main(argv: list[str] | None = None) -> int:
    """Build the database, or with --check list every seed error and write nothing."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="list every seed error; no build")
    parser.add_argument("--github", action="store_true", help="GitHub annotations and summary")
    parser.add_argument("--seed-dir", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not args.check:
        print("Building tariff database from seed files...")
        build_database()
        return 0
    errors = check_seed(load_seed_files(args.seed_dir))
    for error in errors:
        print(_line(f"{error.file}: {error.message}"))
    if args.github and errors:
        report_github(errors)
    print(f"Seed check: {_count(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
