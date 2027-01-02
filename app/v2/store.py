"""The v2 database: one validated document for each version of a tariff.

seed/build_db.py builds it. The service only reads it.
"""

import os
import sqlite3
import tempfile
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.v2.generated.models import Dnsp, State, Tariff

_TABLES = """
CREATE TABLE dnsps (code TEXT PRIMARY KEY, name TEXT, state TEXT, timezone TEXT);
CREATE TABLE tariffs (
    dnsp TEXT, code TEXT, effective_from TEXT, effective_to TEXT, body TEXT,
    PRIMARY KEY (dnsp, code, effective_from)
);
"""
_IN_EFFECT = "effective_from <= :day AND (effective_to IS NULL OR effective_to >= :day)"


@dataclass(frozen=True)
class Distributor:
    """A distributor as the seed declares it."""

    code: str
    name: str
    state: State
    timezone: str

    def local_date(self, instant: datetime) -> date:
        """The date on the distributor's clock at an aware instant."""
        return instant.astimezone(ZoneInfo(self.timezone)).date()


def _row(tariff: Tariff) -> tuple:
    ends = tariff.effective_to and tariff.effective_to.isoformat()
    charges = sorted(tariff.demand_charges, key=lambda c: (-c.rate, c.windows[0].start or ""))
    body = tariff.model_copy(update={"demand_charges": charges})
    return tariff.dnsp, tariff.code, tariff.effective_from.isoformat(), ends, body.model_dump_json()


def build(path: Path, dnsps: Iterable[Distributor], tariffs: Iterable[Tariff]) -> None:
    """Write a new database, then put it at `path`. A failure leaves `path` as it is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(handle)
    try:
        with closing(sqlite3.connect(name)) as db, db:
            db.executescript(_TABLES)
            db.executemany(
                "INSERT INTO dnsps VALUES (?, ?, ?, ?)",
                [(d.code, d.name, d.state.value, d.timezone) for d in dnsps],
            )
            db.executemany("INSERT INTO tariffs VALUES (?, ?, ?, ?, ?)", map(_row, tariffs))
        os.chmod(name, 0o644)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


class Store:
    """Reads the database. Each call opens it read-only, so a missing file is an error."""

    def __init__(self, path: Path) -> None:
        self._uri = f"{path.absolute().as_uri()}?mode=ro"

    def _rows(self, sql: str, **values: str) -> list[tuple]:
        with closing(sqlite3.connect(self._uri, uri=True)) as db:
            return db.execute(sql, values).fetchall()

    def _tariffs(self, where: str, order: str, **values: str) -> list[Tariff]:
        sql = f"SELECT body FROM tariffs WHERE {where} ORDER BY {order}"
        return [Tariff.model_validate_json(body) for (body,) in self._rows(sql, **values)]

    def dnsps(self, now: datetime) -> list[Dnsp]:
        """Every distributor by code, with how many tariffs are in effect on its date at `now`."""
        found = []
        for dnsp in self._distributors():
            [(count,)] = self._rows(
                f"SELECT COUNT(*) FROM tariffs WHERE dnsp = :dnsp AND {_IN_EFFECT}",
                dnsp=dnsp.code, day=dnsp.local_date(now).isoformat(),
            )  # fmt: skip
            found.append(Dnsp(code=dnsp.code, name=dnsp.name, state=dnsp.state,
                              timezone=dnsp.timezone, tariff_count=count))  # fmt: skip
        return found

    def _distributors(self) -> list[Distributor]:
        rows = self._rows("SELECT code, name, state, timezone FROM dnsps ORDER BY code")
        return [Distributor(code, name, State(state), zone) for code, name, state, zone in rows]

    def dnsp(self, code: str) -> Distributor | None:
        return next((d for d in self._distributors() if d.code == code), None)

    def tariffs(self, dnsp: str, day: date) -> list[Tariff]:
        """The distributor's tariffs in effect on `day`, by code."""
        where = f"dnsp = :dnsp AND {_IN_EFFECT}"
        return self._tariffs(where, "code", dnsp=dnsp, day=day.isoformat())

    def version(self, dnsp: str, code: str, day: date) -> Tariff | None:
        """The version of a tariff in effect on `day`."""
        where = f"dnsp = :dnsp AND code = :code AND {_IN_EFFECT}"
        found = self._tariffs(where, "code", dnsp=dnsp, code=code, day=day.isoformat())
        return found[0] if found else None

    def history(self, dnsp: str, code: str) -> list[Tariff]:
        """Every version of a tariff, newest first."""
        where = "dnsp = :dnsp AND code = :code"
        return self._tariffs(where, "effective_from DESC", dnsp=dnsp, code=code)
