"""The v2 database: how it is built, and which version of a tariff it gives for a day (#153)."""

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime

import pytest

from app.v2.generated.models import Tariff
from app.v2.store import Store
from seed import build_db
from seed.check import load_seed_files
from tests.v2.seeds import DNSP, at, demand, rate, seed_file, tariff


def _built(tmp_path, *tariffs, **changes) -> Store:
    path = tmp_path / "v2.db"
    build_db.build_v2(path, seed_file(*tariffs, **changes))
    return Store(path)


@pytest.fixture
def store(tmp_path):
    return _built(
        tmp_path,
        tariff(code="B"),
        tariff(code="A", name="First"),
        tariff(code="A", name="Second", version=2, effective_from="2027-07-01"),
        tariff(code="C", effective_from="2027-07-01"),
        dnsps=[DNSP, DNSP | {"code": "aaa", "name": "Zed"}],
    )


@pytest.mark.parametrize(
    ("day", "name"),
    [("2026-06-30", None), ("2026-07-01", "First"), ("2027-06-30", "First"),
     ("2027-07-01", "Second"), ("2030-01-01", "Second")],
)  # fmt: skip
def test_the_version_in_effect_on_a_day(store, day, name):
    found = store.version("acme", "A", date.fromisoformat(day))
    assert (found and found.name) == name


def test_the_tariffs_in_effect_on_a_day_are_ordered_by_code(store):
    assert [t.code for t in store.tariffs("acme", date(2027, 1, 1))] == ["A", "B"]
    assert [t.code for t in store.tariffs("acme", date(2027, 7, 1))] == ["A", "B", "C"]
    assert store.tariffs("nobody", date(2027, 1, 1)) == []


def test_history_is_every_version_newest_first(store):
    history = store.history("acme", "A")
    assert [(t.name, t.effective_to) for t in history] == [
        ("Second", None), ("First", date(2027, 7, 1)),
    ]  # fmt: skip
    assert store.history("acme", "nothing") == []


def test_distributors_are_ordered_by_code_and_count_todays_tariffs(store):
    def counts(now: datetime) -> list[tuple[str, int]]:
        return [(d.code, d.tariff_count) for d in store.dnsps(now)]

    # Sydney is ahead of UTC, so its 1 July starts at 14:00 UTC on 30 June.
    assert counts(datetime(2027, 6, 30, 13, 59, tzinfo=UTC)) == [("aaa", 0), ("acme", 2)]
    assert counts(datetime(2027, 6, 30, 14, 0, tzinfo=UTC)) == [("aaa", 0), ("acme", 3)]


def test_one_distributor(store):
    assert store.dnsp("acme").timezone == "Australia/Sydney"
    assert store.dnsp("nobody") is None


def test_a_stored_tariff_is_the_seeds_without_its_notes(tmp_path):
    seed = tariff(notes="seed only", verified_by="official_price_list")
    stored = _built(tmp_path, seed).version("acme", "T1", date(2027, 1, 1))
    assert type(stored) is Tariff
    expected = {k: v for k, v in seed.items() if k not in ("notes", "verified_by")}
    assert stored.model_dump(mode="json") == expected | {"effective_to": None}


def test_demand_charges_are_stored_highest_rate_first(tmp_path):
    low = demand(at("10:00", "14:00"), 2.0, "off_peak")
    late, early = demand(at("17:00", "21:00"), 5.0), demand(at("07:00", "09:00"), 5.0, "shoulder")
    seed = tariff(tariff_type="demand", demand_charges=[low, late, early])
    stored = _built(tmp_path, seed).version("acme", "T1", date(2027, 1, 1))
    assert [c.windows[0].start for c in stored.demand_charges] == ["07:00", "17:00", "10:00"]


@pytest.mark.parametrize(
    "wrong",
    [tariff(name=""), tariff(rates=[rate(price="abc")]), tariff(rates=None)],
)
def test_a_wrong_seed_keeps_the_old_database(tmp_path, wrong):
    path = tmp_path / "v2.db"
    build_db.build_v2(path, seed_file(tariff()))
    before = path.read_bytes()
    with pytest.raises(ValueError, match="acme/T1"):
        build_db.build_v2(path, seed_file(wrong))
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["v2.db"]


def test_a_build_that_fails_part_way_keeps_the_old_database(tmp_path, monkeypatch):
    path = tmp_path / "v2.db"
    build_db.build_v2(path, seed_file(tariff()))
    before = path.read_bytes()

    def fails(*args):
        raise OSError("disk full")

    monkeypatch.setattr("app.v2.store.os.replace", fails)
    with pytest.raises(OSError, match="disk full"):
        build_db.build_v2(path, seed_file(tariff(code="T2")))
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["v2.db"]


def test_a_v1_build_that_fails_part_way_keeps_the_old_database(tmp_path, monkeypatch):
    path = tmp_path / "v1.db"
    path.write_bytes(b"the old database")
    populate = build_db.v1.populate

    def fails(session, files):
        populate(session, files[:3])
        raise OSError("disk full")

    monkeypatch.setattr(build_db.v1, "DB_PATH", path)
    monkeypatch.setattr(build_db.v1, "populate", fails)
    with pytest.raises(OSError, match="disk full"):
        build_db.v1.build_database()
    assert path.read_bytes() == b"the old database"
    assert [p.name for p in tmp_path.iterdir()] == ["v1.db"]


def test_a_v1_build_replaces_the_old_database(tmp_path, monkeypatch):
    path = tmp_path / "v1.db"
    path.write_bytes(b"the old database")
    monkeypatch.setattr(build_db.v1, "DB_PATH", path)
    build_db.v1.build_database()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM tariff").fetchone() == (143,)
    assert [p.name for p in tmp_path.iterdir()] == ["v1.db"]


def test_a_wrong_v2_seed_stops_the_build_before_v1(monkeypatch):
    built = []
    monkeypatch.setattr(build_db, "load_seed_files", lambda: seed_file(tariff(name="")))
    monkeypatch.setattr(build_db.v1, "build_database", lambda: built.append("v1"))
    with pytest.raises(ValueError, match="acme/T1"):
        build_db.main([])
    assert built == []


def test_a_missing_database_is_an_error_not_an_empty_service(tmp_path):
    with pytest.raises(Exception, match="unable to open"):
        Store(tmp_path / "missing.db").dnsps(datetime.now(UTC))
    assert not list(tmp_path.iterdir())


def _paths(tmp_path, monkeypatch) -> tuple:
    v1, v2 = tmp_path / "data" / "v1.db", tmp_path / "data" / "v2.db"
    monkeypatch.setattr(build_db.v1, "DB_PATH", v1)
    monkeypatch.setattr(build_db, "V2_DB_PATH", v2)
    return v1, v2


def test_the_build_command_builds_both_versions(tmp_path, monkeypatch):
    v1, v2 = _paths(tmp_path, monkeypatch)
    assert build_db.main([]) == 0
    with closing(sqlite3.connect(v1)) as db:
        assert db.execute("SELECT COUNT(*) FROM tariff").fetchone() == (143,)
    seeded = [t for data in load_seed_files() for t in data["tariffs"]]
    counts = [d.tariff_count for d in Store(v2).dnsps(datetime(2027, 1, 2, tzinfo=UTC))]
    assert sum(counts) == len(seeded)
    assert sorted(p.name for p in v1.parent.iterdir()) == ["v1.db", "v2.db"]
    assert [p.stat().st_mode & 0o777 for p in (v1, v2)] == [0o644, 0o644]


def test_a_v2_write_that_fails_keeps_both_old_databases(tmp_path, monkeypatch):
    v1, v2 = _paths(tmp_path, monkeypatch)
    v1.parent.mkdir()
    for path in (v1, v2):
        path.write_bytes(b"old")

    def fails(*args):
        raise OSError("disk full")

    monkeypatch.setattr("app.v2.store._row", fails)
    with pytest.raises(OSError, match="disk full"):
        build_db.main([])
    assert [p.read_bytes() for p in (v1, v2)] == [b"old", b"old"]
    assert sorted(p.name for p in v1.parent.iterdir()) == ["v1.db", "v2.db"]
