"""The source scan: target year, page statuses and issue actions (#23, #61). No network."""

import json
from datetime import date

import pytest

from scan import check_sources as scan

JULY = date(2027, 7, 1)


def tariff(code: str, start: str, expected: str | None, dnsp: str = "energex") -> dict:
    return {"dnsp": dnsp, "code": code, "effective_from": start, "prices_expected_until": expected}


def seed(*tariffs: dict) -> list[dict]:
    return [{"dnsps": [{"code": "energex", "name": "Energex"}], "tariffs": list(tariffs)}]


SEED = seed(tariff("T1", "2026-07-01", "2027-07-01"), tariff("T2", "2026-07-01", "2027-07-01"))
TARGET = scan.target_year(SEED, date(2027, 1, 10))


def page(*links: tuple[str, str]) -> str:
    return "".join(f'<p><a href="{href}">{text}</a></p>' for href, text in links)


# ── Target year and alert dates ──


def test_target_year_is_the_earliest_expiry_ahead():
    assert TARGET.expiry == JULY
    assert TARGET.label == "2027-28"


@pytest.mark.parametrize(
    "text",
    ["Price list 2027-28", "Prices 2027\u201328", "Tariffs 2027/28", "Pricing 2027-2028",
     "Tariff guide FY28"],
)
def test_year_labels_match(text):
    assert TARGET.pattern.search(text)


@pytest.mark.parametrize(
    "text", ["Indicative prices 2027-29", "Prices 2026-27", "FY287", "12027-28", "Ref 2027-281"]
)
def test_other_years_do_not_match(text):
    assert not TARGET.pattern.search(text)


def test_no_target_when_every_expiry_has_passed():
    assert scan.target_year(SEED, date(2027, 7, 2)) is None


def test_thresholds_for_1_july():
    assert scan.thresholds(JULY) == [date(2027, 4, 1), date(2027, 6, 1), date(2027, 6, 17)]


def test_thresholds_cross_a_year():
    assert scan.thresholds(date(2028, 2, 1))[:2] == [date(2027, 11, 1), date(2028, 1, 1)]


# ── Page and AER statuses ──


def test_page_linking_the_next_price_list_is_found():
    html = page(("/files/network-price-list-2027-28.pdf", "Network Price List"),
                ("/files/loss-factors-2027-28.pdf", "Distribution loss factors 2027-28"))
    result = scan.page_status("u", html, None, TARGET)
    assert result.state == "found"
    assert result.links == ("/files/network-price-list-2027-28.pdf",)


def test_page_with_only_this_years_links_is_not_found():
    html = page(("/a.pdf", "Network Price List 2026-27"), ("/b.pdf", "Indicative prices 2027-29"))
    assert scan.page_status("u", html, None, TARGET).state == "not found"


def test_page_with_no_links_is_unreachable():
    result = scan.page_status("u", "<div id='app'></div><script>render()</script>", None, TARGET)
    assert (result.state, result.reason) == ("unreachable", "no links in the page")


def test_fetch_error_is_unreachable_with_its_reason():
    result = scan.page_status("u", None, "HTTP 403", TARGET)
    assert (result.state, result.reason) == ("unreachable", "HTTP 403")


@pytest.mark.parametrize(
    ("code", "state"),
    [(200, "found"), (404, "not found"), (403, "unreachable"), (None, "unreachable")],
)
def test_aer_proposal_status(code, state):
    assert scan.aer_status("u", code, None).state == state


# ── DNSP status ──


def test_loaded_when_every_tariff_has_a_later_version():
    loaded = seed(
        tariff("T1", "2026-07-01", "2027-07-01"), tariff("T1", "2027-07-01", "2028-07-01"),
        tariff("T2", "2026-07-01", "2027-07-01"), tariff("T2", "2027-07-01", "2028-07-01"),
    )
    found = [scan.PageResult("u", "found", ("u",))]
    assert scan.dnsp_status("energex", "Energex", loaded, TARGET, found).state == "loaded"


def test_not_loaded_while_one_tariff_lacks_its_new_version():
    partial = seed(
        tariff("T1", "2026-07-01", "2027-07-01"), tariff("T1", "2027-07-01", "2028-07-01"),
        tariff("T2", "2026-07-01", "2027-07-01"),
    )
    assert not scan.is_loaded(partial, "energex", JULY)


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (["not found", "found"], "found"),
        (["unreachable", "found"], "found"),
        (["not found", "unreachable"], "unreachable"),
        (["not found", "not found"], "not found"),
    ],
)
def test_dnsp_status_from_its_pages(states, expected):
    pages = [scan.PageResult("u", s) for s in states]
    assert scan.dnsp_status("energex", "Energex", SEED, TARGET, pages).state == expected


def test_scan_reads_the_aer_address_and_each_page():
    sources = {
        "aer_proposal": "https://aer/{slug}-{label}-pricing-proposal",
        "dnsps": {"energex": {"aer_slug": "energex", "pages": ["https://energex/prices"]}},
    }
    calls = []

    def fetcher(url):
        calls.append(url)
        if "aer" in url:
            return 404, None, "HTTP 404"
        return 200, page(("/p-2027-28.pdf", "Price list")), None

    [status] = scan.scan(SEED, sources, TARGET, fetcher)
    assert calls == ["https://aer/energex-2027-28-pricing-proposal", "https://energex/prices"]
    assert (status.name, status.state) == ("Energex", "found")


def test_every_seeded_dnsp_has_a_source():
    sources = json.loads(scan.SOURCES.read_text())
    seeded = {d["code"] for data in scan.load_seed() for d in data.get("dnsps", [])}
    assert set(sources["dnsps"]) == seeded


# ── Issue actions ──


def status(state: str) -> scan.DnspStatus:
    return scan.DnspStatus("energex", "Energex", state, [scan.PageResult("u", state)])


def open_issue(state: str, alerts: str = "", number: int = 7) -> dict:
    body = f"text\n<!-- source-scan: state={state}; alerts={alerts} -->"
    return {"number": number, "title": "Energex: 2027-28 prices", "body": body}


def kinds(actions):
    return [a.kind for a in actions]


def test_quiet_dnsp_with_no_issue_gets_nothing():
    assert scan.plan_issue_actions([status("not found")], [], TARGET, date(2027, 1, 10)) == []


def test_first_found_opens_an_issue():
    [action] = scan.plan_issue_actions([status("found")], [], TARGET, date(2027, 1, 10))
    assert (action.kind, action.title) == ("open", "Energex: 2027-28 prices")
    assert action.body.startswith("No story: operations")
    assert "state=found; alerts= -->" in action.body


def test_first_threshold_opens_an_issue_even_when_not_found():
    [action] = scan.plan_issue_actions([status("not found")], [], TARGET, date(2027, 4, 1))
    assert action.kind == "open"
    assert "alerts=2027-04-01 -->" in action.body


def test_unchanged_issue_is_updated_without_a_comment():
    actions = scan.plan_issue_actions(
        [status("not found")], [open_issue("not found", "2027-04-01")], TARGET, date(2027, 4, 8)
    )
    assert kinds(actions) == ["update"]
    assert actions[0].number == 7


def test_status_change_comments():
    actions = scan.plan_issue_actions(
        [status("found")], [open_issue("not found", "2027-04-01")], TARGET, date(2027, 4, 8)
    )
    assert kinds(actions) == ["update", "comment"]
    assert "Status changed to **found** (was not found)" in actions[1].comment


def test_passed_threshold_comments_once():
    issue = open_issue("not found", "2027-04-01")
    actions = scan.plan_issue_actions([status("not found")], [issue], TARGET, date(2027, 6, 1))
    assert kinds(actions) == ["update", "comment"]
    assert "30 days" in actions[1].comment
    assert "alerts=2027-04-01,2027-06-01 -->" in actions[0].body


def test_loaded_closes_the_issue_and_opens_nothing():
    actions = scan.plan_issue_actions(
        [status("loaded")], [open_issue("found")], TARGET, date(2027, 6, 20)
    )
    assert kinds(actions) == ["close"]
    assert scan.plan_issue_actions([status("loaded")], [], TARGET, date(2027, 6, 20)) == []


def test_never_two_issues_for_one_dnsp_and_year():
    actions = scan.plan_issue_actions(
        [status("found")], [open_issue("found", "2027-04-01")], TARGET, date(2027, 4, 8)
    )
    assert "open" not in kinds(actions)
