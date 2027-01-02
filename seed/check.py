"""Read the seed files and list every error in them.

A seed tariff is a Tariff of the API contract, with two keys the API does not serve: `notes` and
`verified_by`. The generated model checks its shape. The rules here check what a schema cannot:
when prices overlap, which version follows which, and that labels agree with prices.
"""

import json
import math
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations, product
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, ValidationError

from app.v2.clock import runs_on, times
from app.v2.generated.models import (
    BilledPeak,
    Block,
    Circuit,
    Days,
    DemandCharge,
    ExportType,
    PriceWindow,
    Rate,
    State,
    Tariff,
    TariffType,
)
from app.v2.store import Distributor

SEED_DIR = Path(__file__).resolve().parent
FILE_KEYS = {"metadata", "dnsps", "tariffs"}
ALL_MONTHS = frozenset(range(1, 13))


class SeedDemandCharge(DemandCharge):
    """A demand charge as a seed file holds it. `active` is for a moment, so never seeded."""

    active: None = None


class SeedTariff(Tariff):
    """A tariff as a seed file holds it. An omitted end is the next version's start."""

    effective_to: date | None = None
    demand_charges: list[SeedDemandCharge]
    notes: str | None = None
    verified_by: str | None = None


class SeedDnsp(BaseModel):
    """A distributor as a seed file declares it."""

    model_config = ConfigDict(extra="forbid")
    code: str
    name: str
    state: State
    timezone: str


@dataclass(frozen=True)
class SeedError:
    """One seed problem: the file, tariff and field it is in, and what is wrong (#66).

    An entry of a list is counted from 1, as in `rates.2.start`.
    """

    file: str
    dnsp: str | None
    code: str | None
    field: str | None
    message: str

    def __str__(self) -> str:
        tariff = f"{self.dnsp}/{self.code}" if self.code else self.dnsp
        where = " ".join(part for part in (tariff, self.field) if part)
        return f"{self.file}: {where}: {self.message}" if where else f"{self.file}: {self.message}"


@dataclass
class Seed:
    """What the files hold that is usable, and every error."""

    dnsps: dict[str, Distributor] = field(default_factory=dict)
    tariffs: list[Tariff] = field(default_factory=list)
    errors: list[SeedError] = field(default_factory=list)


Problem = tuple[str | None, str]


def load_seed_files(seed_dir: Path | None = None) -> list[dict]:
    """Each JSON file of the folder, marked with its name in `_file`."""
    files = []
    for path in sorted((seed_dir or SEED_DIR).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            data = {"_error": f"not valid JSON: {error}"}
        if not isinstance(data, dict):
            data = {"_error": "not a JSON object"}
        files.append(data | {"_file": path.name})
    return files


def _path(loc: tuple) -> str:
    return ".".join(str(part + 1) if isinstance(part, int) else part for part in loc)


def _leaves(value: Any, loc: tuple = ()) -> Iterator[tuple[tuple, Any]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _leaves(item, (*loc, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _leaves(item, (*loc, index))
    else:
        yield loc, value


def _read(model: type[BaseModel], row: Any) -> tuple[Any, list[Problem]]:
    """The row as `model`, read strictly as JSON, or what is wrong with it."""
    leaves = list(_leaves(row))
    infinite = [
        (_path(loc), "must be a finite number") for loc, value in leaves
        if isinstance(value, float) and not math.isfinite(value)
    ]
    if infinite:
        return None, infinite
    problems: list[Problem] = [
        (_path(loc), "is empty") for loc, value in leaves if value == "" and loc
    ]
    try:
        parsed = model.model_validate_json(json.dumps(row), strict=True)
    except ValidationError as error:
        problems += [(_path(e["loc"]) or None, e["msg"]) for e in error.errors()]
        return None, problems
    return (None if problems else parsed), problems


def _window_problems(name: str, window: PriceWindow) -> Iterator[Problem]:
    if (window.start is None) != (window.end is None):
        given, missing = ("start", "end") if window.end is None else ("end", "start")
        yield f"{name}.{missing}", f"has a {given} and no {missing}"
    elif window.start is not None and window.start == window.end:
        yield f"{name}.start", "equals end. All day is a null start and end"
    if window.days == Days.all and window.public_holidays is not None:
        yield f"{name}.public_holidays", "must be null when the price applies every day"
    if window.days != Days.all and window.public_holidays is None:
        yield f"{name}.public_holidays", f"a {window.days.value} price needs a holiday rule"
    if window.months is not None and len(set(window.months)) != len(window.months):
        yield f"{name}.months", "names a month twice"


def overlap(a: PriceWindow, b: PriceWindow) -> bool:
    """Whether both can apply at one moment: a shared month, kind of day and minute."""
    if not set(a.months or ALL_MONTHS) & set(b.months or ALL_MONTHS):
        return False
    shared_day = any(
        all(runs_on(w.days, w.public_holidays, weekend=weekend, holiday=holiday) for w in (a, b))
        for weekend, holiday in product((False, True), repeat=2)
    )
    return shared_day and any(
        (end_a is None or start_b < end_a) and (end_b is None or start_a < end_b)
        for (start_a, end_a), (start_b, end_b) in product(times(a), times(b))
    )


def _alike(a: PriceWindow, b: PriceWindow) -> bool:
    """Both timed, or both all day. An all-day window of a rate gives way to a timed one."""
    return (a.start is None) == (b.start is None)


def _meet(a: Rate, b: Rate) -> bool:
    return any(_alike(v, w) and overlap(v, w) for v, w in product(a.windows, b.windows))


def _set(rate: Rate) -> tuple:
    """What the blocks of one set share: a circuit and the same windows."""
    return rate.circuit, tuple(sorted(map(repr, rate.windows)))


def _rate_problems(tariff: Tariff) -> Iterator[Problem]:
    for (i, a), (j, b) in combinations(enumerate(tariff.rates, start=1), 2):
        blocks = a.block and b.block and a.block != b.block and _set(a) == _set(b)
        if a.circuit == b.circuit and not blocks and _meet(a, b):
            yield f"rates.{j}", f"overlaps rates.{i}, on the same circuit"
    sets: dict[tuple, list[tuple[int, Block]]] = defaultdict(list)
    for i, rate in enumerate(tariff.rates, start=1):
        if rate.block:
            sets[_set(rate)].append((i, rate.block))
    for found in sets.values():
        yield from _block_problems(sorted(found, key=lambda pair: pair[1].from_kwh))


def _block_problems(blocks: list[tuple[int, Block]]) -> Iterator[Problem]:
    """Blocks in order run from 0, each from where the last ends, and only the last is open."""
    per, reached = blocks[0][1].per, 0.0
    for (i, block), following in zip(blocks, [*(b for _, b in blocks[1:]), None]):
        name = f"rates.{i}.block"
        if block.per != per:
            yield f"{name}.per", f"is {block.per.value}, and the first block's is {per.value}"
        if block.from_kwh != reached:
            yield f"{name}.from_kwh", f"is {block.from_kwh:g}, and must be {reached:g}"
        if block.to_kwh is not None and block.to_kwh <= block.from_kwh:
            yield f"{name}.to_kwh", "must be above from_kwh"
        if following is None and block.to_kwh is not None:
            yield f"{name}.to_kwh", "must be null: the last block has no end"
        if following is not None and block.to_kwh is None:
            yield f"{name}.to_kwh", f"is null, and a block starts at {following.from_kwh:g}"
        reached = following.from_kwh if block.to_kwh is None and following else block.to_kwh


def _export_problems(tariff: Tariff) -> Iterator[Problem]:
    types = {price.export_type for price in tariff.exports}
    for i, price in enumerate(tariff.exports, start=1):
        if price.export_type == ExportType.credit and price.allowance is not None:
            yield f"exports.{i}.allowance", "a credit has no allowance"
        if len(types) > 1 and any(window.start is None for window in price.windows):
            yield f"exports.{i}", "applies all day in a tariff that also prices the other way"
    for (i, a), (j, b) in combinations(enumerate(tariff.exports, start=1), 2):
        if a.export_type == b.export_type and any(
            overlap(v, w) for v, w in product(a.windows, b.windows)
        ):
            yield f"exports.{j}", f"overlaps exports.{i}, also a {a.export_type.value}"


def _demand_problems(tariff: Tariff) -> Iterator[Problem]:
    units = sorted({charge.unit.value for charge in tariff.demand_charges})
    if len(units) > 1:
        yield "demand_charges", f"mix units {units}"
    daily = {charge.billed_peak == BilledPeak.day for charge in tariff.demand_charges}
    if len(daily) > 1:
        yield "demand_charges", "mix a billed_peak of day, whose rate is for a day, with another"
    seen: dict[tuple, int] = {}
    for i, charge in enumerate(tariff.demand_charges, start=1):
        name = f"demand_charges.{i}"
        if charge.minimum is not None and charge.above is not None:
            yield f"{name}.minimum", "cannot be set together with above"
        measured = frozenset(charge.windows[0].months or ALL_MONTHS)
        for j, window in enumerate(charge.windows[1:], start=2):
            if frozenset(window.months or ALL_MONTHS) != measured:
                yield f"{name}.windows.{j}.months", "the windows of a charge need the same months"
        first = seen.setdefault((charge.period, measured), i)
        if first != i:
            yield name, f"has the period and months of demand_charges.{first}: they are one charge"
        if charge.billed_months is None:
            continue
        if len(set(charge.billed_months)) != len(charge.billed_months):
            yield f"{name}.billed_months", "names a month twice"
        unbilled = sorted(measured - set(charge.billed_months))
        if unbilled:
            months = ", ".join(map(str, unbilled))
            yield f"{name}.billed_months", f"leaves out months that are measured: {months}"


def expected_type(tariff: Tariff) -> TariffType:
    """The type the tariff's own prices give."""
    if not tariff.rates and not tariff.demand_charges:
        return TariffType.export
    if tariff.rates and all(rate.circuit == Circuit.controlled_load for rate in tariff.rates):
        return TariffType.controlled_load
    periods = {rate.period for rate in tariff.rates if rate.circuit == Circuit.general}
    if tariff.demand_charges:
        return TariffType.demand if len(periods) <= 1 else TariffType.tou_demand
    return TariffType.flat if len(periods) == 1 else TariffType.tou


def _tariff_problems(tariff: Tariff) -> Iterator[Problem]:
    for section in ("rates", "demand_charges", "exports"):
        for i, row in enumerate(getattr(tariff, section), start=1):
            name = f"{section}.{i}.windows"
            for j, window in enumerate(row.windows, start=1):
                yield from _window_problems(f"{name}.{j}", window)
            for (j, a), (k, b) in combinations(enumerate(row.windows, start=1), 2):
                if overlap(a, b) and (section != "rates" or _alike(a, b)):
                    yield f"{name}.{k}", f"overlaps {name}.{j}"
    yield from _rate_problems(tariff)
    yield from _export_problems(tariff)
    yield from _demand_problems(tariff)
    if (tariff.daily_supply_charge or 0) < 0:
        yield "daily_supply_charge", "must be 0 or more"
    if not (tariff.rates or tariff.demand_charges or tariff.exports):
        yield None, "has no price"
        return
    expected = expected_type(tariff)
    if tariff.tariff_type != expected:
        yield "tariff_type", f"must be '{expected.value}', by its prices"


def _rows(data: dict, section: str, errors: list[SeedError]) -> list[dict]:
    """The objects of a file's section. Anything else is an error."""
    rows = data.get(section, [])
    if not isinstance(rows, list):
        errors.append(SeedError(data["_file"], None, None, section, "must be a list"))
        return []
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            message = f"entry {i} is not an object"
            errors.append(SeedError(data["_file"], None, None, section, message))
    return [row for row in rows if isinstance(row, dict)]


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _known_zone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError):  # unknown, malformed, or a folder
        return False
    return True


def _read_dnsps(data: dict, seed: Seed, declared: set[str]) -> None:
    for row in _rows(data, "dnsps", seed.errors):
        code = _text(row.get("code"))
        dnsp, problems = _read(SeedDnsp, row)
        if not any(name == "timezone" for name, _ in problems):
            zone = row.get("timezone")
            if isinstance(zone, str) and not _known_zone(zone):
                problems.append(("timezone", f"{zone!r} is not an IANA timezone"))
        if code in declared:
            problems.append(("code", "is declared twice"))
        seed.errors += [SeedError(data["_file"], code, None, *problem) for problem in problems]
        if code:
            # Declared, even if wrong, so its tariffs are not reported as well.
            declared.add(code)
        if dnsp and not problems:
            seed.dnsps[dnsp.code] = Distributor(dnsp.code, dnsp.name, dnsp.state, dnsp.timezone)


def _check_versions(rows: list[tuple[str, SeedTariff]], errors: list[SeedError]) -> None:
    """Fill each omitted end, and report a version misnumbered or that does not meet the next."""
    versions: dict[tuple[str, str], list[tuple[str, SeedTariff]]] = defaultdict(list)
    for file, tariff in rows:
        versions[tariff.dnsp, tariff.code].append((file, tariff))
    for (dnsp, code), found in versions.items():
        found.sort(key=lambda pair: pair[1].effective_from)
        for number, (file, tariff) in enumerate(found, start=1):
            if tariff.version != number:
                message = (
                    f"is {tariff.version}, and must be {number}: versions count from 1 by "
                    "effective_from"
                )
                errors.append(SeedError(file, dnsp, code, "version", message))
        for (file, tariff), following in zip(found, [*(t for _, t in found[1:]), None]):
            start, end = tariff.effective_from, tariff.effective_to
            if following is None:
                # An end on the last version is the day the tariff is withdrawn.
                if end is not None and end <= start:
                    message = f"ends on {end}, and must be after {start}, when it starts"
                    errors.append(SeedError(file, dnsp, code, "effective_to", message))
            elif following.effective_from == start:
                message = f"two versions start on {start}: a version is given twice"
                errors.append(SeedError(file, dnsp, code, "effective_from", message))
            elif end is None:
                tariff.effective_to = following.effective_from
            elif end != following.effective_from:
                message = (
                    f"the version from {start} ends on {end}, and the next starts on "
                    f"{following.effective_from}"
                )
                errors.append(SeedError(file, dnsp, code, "effective_to", message))


def read_seed(files: list[dict]) -> Seed:
    """Everything usable in the files, and every error. It never raises for a wrong seed."""
    seed = Seed()
    declared: set[str] = set()
    for data in files:
        if "_error" in data:
            seed.errors.append(SeedError(data["_file"], None, None, None, data["_error"]))
            continue
        for key in sorted(data.keys() - FILE_KEYS - {"_file"}):
            seed.errors.append(SeedError(data["_file"], None, None, key, "is not a seed key"))
        _read_dnsps(data, seed, declared)

    rows: list[tuple[str, SeedTariff]] = []
    for data in files:
        if "_error" in data:
            continue
        for row in _rows(data, "tariffs", seed.errors):
            dnsp, code = _text(row.get("dnsp")), _text(row.get("code"))
            tariff, problems = _read(SeedTariff, row)
            if dnsp and dnsp not in declared:
                problems.append(("dnsp", f"{dnsp!r} is not declared in any file"))
            if tariff:
                problems += _tariff_problems(tariff)
                rows.append((data["_file"], tariff))
            seed.errors += [SeedError(data["_file"], dnsp, code, *problem) for problem in problems]
    _check_versions(rows, seed.errors)
    served = set(Tariff.model_fields)
    seed.tariffs = [Tariff.model_validate(t.model_dump(include=served)) for _, t in rows]
    return seed


def check_seed(files: list[dict]) -> list[SeedError]:
    """Every seed error."""
    return read_seed(files).errors
