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
TARGET = scan.dnsp_target(SEED, "energex")


def page(*links: tuple[str, str]) -> str:
    return "".join(f'<p><a href="{href}">{text}</a></p>' for href, text in links)


# ── Target year and alert dates ──


def test_target_is_the_earliest_expiry_of_the_newest_versions():
    assert TARGET.expiry == JULY
    assert TARGET.label == "2027-28"


def test_target_moves_on_once_every_tariff_is_loaded():
    loaded = seed(
        tariff("T1", "2026-07-01", "2027-07-01"), tariff("T1", "2027-07-01", "2028-07-01"),
        tariff("T2", "2026-07-01", "2027-07-01"), tariff("T2", "2027-07-01", "2028-07-01"),
    )
    assert scan.dnsp_target(loaded, "energex").label == "2028-29"


def test_target_stays_while_one_tariff_lacks_its_new_version():
    partial = seed(
        tariff("T1", "2026-07-01", "2027-07-01"), tariff("T1", "2027-07-01", "2028-07-01"),
        tariff("T2", "2026-07-01", "2027-07-01"),
    )
    assert scan.dnsp_target(partial, "energex").label == "2027-28"


def test_each_dnsp_keeps_its_own_year():
    # Review of 0.13.0: one DNSP loading must not move another's year on.
    mixed = seed(tariff("T1", "2027-07-01", "2028-07-01"),
                 tariff("A1", "2026-07-01", "2027-07-01", dnsp="ausgrid"))
    assert scan.dnsp_target(mixed, "energex").label == "2028-29"
    assert scan.dnsp_target(mixed, "ausgrid").label == "2027-28"


@pytest.mark.parametrize(
    "text",
    ["Price list 2027-28", "Prices 2027\u201328", "Tariffs 2027/28", "Pricing 2027-2028",
     "Tariff guide FY28", "Network_Tariffs_FY28.pdf", "prices_2027_28.xlsx"],
)
def test_year_labels_match(text):
    assert TARGET.pattern.search(text)


@pytest.mark.parametrize(
    "text", ["Indicative prices 2027-29", "Prices 2026-27", "FY287", "12027-28", "Ref 2027-281"]
)
def test_other_years_do_not_match(text):
    assert not TARGET.pattern.search(text)


def test_a_withdrawn_tariff_does_not_hold_the_year_back():
    """Its last version has an end, so it gets no new prices (#122)."""
    gone = tariff("T2", "2026-07-01", "2027-07-01") | {"effective_to": "2027-07-01"}
    loaded = seed(
        tariff("T1", "2026-07-01", "2027-07-01"), tariff("T1", "2027-07-01", "2028-07-01"), gone
    )
    assert scan.dnsp_target(loaded, "energex").label == "2028-29"
    assert scan.dnsp_target(seed(gone), "energex") is None


def test_an_end_on_an_older_version_is_not_a_withdrawal():
    older = tariff("T1", "2026-07-01", "2027-07-01") | {"effective_to": "2027-07-01"}
    loaded = seed(older, tariff("T1", "2027-07-01", "2028-07-01"))
    assert scan.dnsp_target(loaded, "energex").label == "2028-29"


def test_no_target_without_an_expected_end():
    assert scan.dnsp_target(seed(tariff("T1", "2026-07-01", None)), "energex") is None


def test_thresholds_for_1_july():
    assert scan.thresholds(JULY) == [date(2027, 4, 1), date(2027, 6, 1), date(2027, 6, 17)]


def test_thresholds_clamp_to_the_month_end():
    assert scan.thresholds(date(2027, 5, 31))[:2] == [date(2027, 2, 28), date(2027, 4, 30)]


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
    result = scan.page_status("u", None, "HTTP 500", TARGET, code=500)
    assert (result.state, result.reason) == ("unreachable", "HTTP 500")


def test_timeout_is_unreachable():
    result = scan.page_status("u", None, "timed out", TARGET)
    assert (result.state, result.reason) == ("unreachable", "timed out")


def test_refused_page_is_blocked():
    # #126: Energex, Essential and Power and Water answer 403 to automated requests.
    result = scan.page_status("u", None, "HTTP 403", TARGET, code=403)
    assert result.state == "blocked"
    assert "download by hand" in result.reason


def aer_page(proposal: str | None = "2027-03-30", decision: str | None = None) -> str:
    """The AER proposal page's milestone sidebar, as served on 2026-12-24."""

    def milestone(title: str, day: str | None) -> str:
        when = (f'<div class="milestones__date"><time datetime="{day}T12:00:00Z">{day}</time>'
                "</div>") if day else ""
        return ('<div class="milestones__item"><div class="milestones__milestone">'
                f'<div class="milestones__title"><a href="/x/{title.lower()}">{title}</a></div>'
                f"{when}</div></div>")

    items = milestone("Proposal", proposal) + milestone("Decision", decision)
    return (f'<div class="project-milestones milestones"><h3><a href="/x">Overview</a></h3>'
            f"{items}</div>"
            '<div class="field__label">Effective date</div><div class="field__item">'
            '<time datetime="2027-07-01T12:00:00Z">1 July 2027</time></div>')


def test_aer_milestones_read_from_the_sidebar():
    html = aer_page("2027-03-30", "2027-04-22")
    assert scan.aer_milestones(html) == {"Proposal": date(2027, 3, 30),
                                         "Decision": date(2027, 4, 22)}


def test_aer_milestone_with_no_date_is_left_out():
    assert scan.aer_milestones(aer_page("2027-03-30", None)) == {"Proposal": date(2027, 3, 30)}


def test_aer_decision_dated_on_or_before_today_is_approved():
    html = aer_page("2027-03-30", "2027-04-22")
    result = scan.aer_status("u", 200, html, None, date(2027, 4, 22))
    assert (result.state, result.reason) == ("approved", "decision 2027-04-22")


def test_aer_decision_dated_after_today_is_still_proposed():
    html = aer_page("2027-03-30", "2027-04-22")
    result = scan.aer_status("u", 200, html, None, date(2027, 4, 21))
    assert (result.state, result.reason) == ("proposed", "proposal 2027-03-30")


def test_aer_page_without_a_decision_is_proposed():
    result = scan.aer_status("u", 200, aer_page("2027-03-30"), None, date(2027, 4, 1))
    assert (result.state, result.reason) == ("proposed", "proposal 2027-03-30")


def test_aer_page_with_no_milestones_is_unreachable():
    # A changed layout, or a 200 that is not a proposal page, must not read as approved or
    # proposed (review of #126).
    result = scan.aer_status("u", 200, "<p>Pricing proposal</p>", None, date(2027, 4, 1))
    assert (result.state, result.reason) == ("unreachable", "no Proposal milestone in the page")


def test_aer_decision_box_without_a_date_takes_no_later_date():
    # Review of #126: an empty Decision date box took the page's next <time> as its date.
    html = aer_page("2027-03-30", "2027-04-22").replace(
        '<time datetime="2027-04-22T12:00:00Z">2027-04-22</time>', "TBC"
    ) + '<time datetime="2027-01-01T12:00:00Z">1 January 2027</time>'
    assert "Decision" not in scan.aer_milestones(html)
    assert scan.aer_status("u", 200, html, None, date(2027, 5, 1)).state == "proposed"


def test_aer_milestone_date_is_brisbanes():
    # 14:00 UTC on 21 April is midnight on 22 April in Brisbane.
    html = aer_page("2027-03-30", "2027-04-22").replace(
        "2027-04-22T12:00:00Z", "2027-04-21T14:00:00Z")
    assert scan.aer_milestones(html)["Decision"] == date(2027, 4, 22)


def test_aer_page_refusing_the_request_is_unreachable():
    result = scan.aer_status("u", 403, None, "HTTP 403", date(2027, 4, 1))
    assert (result.state, result.reason) == ("unreachable", "HTTP 403")


@pytest.mark.parametrize(
    ("code", "state"),
    [(404, "not found"), (403, "unreachable"), (500, "unreachable"), (None, "unreachable")],
)
def test_aer_proposal_status(code, state):
    assert scan.aer_status("u", code, None, None, date(2027, 4, 1)).state == state


# ── DNSP status ──


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (["not found", "found"], "found"),
        (["unreachable", "found"], "found"),
        (["not found", "unreachable"], "unreachable"),
        (["not found", "not found"], "not found"),
        (["approved", "found"], "approved"),
        (["proposed", "found"], "proposed"),
        (["proposed", "approved"], "approved"),
        (["not found", "blocked"], "blocked"),
        (["unreachable", "blocked"], "blocked"),
        (["proposed", "blocked"], "proposed"),
    ],
)
def test_dnsp_state_from_its_pages(states, expected):
    assert scan.dnsp_state([scan.PageResult("u", s) for s in states]) == expected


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

    [status] = scan.scan(SEED, sources, fetcher, date(2027, 4, 1))
    assert calls == ["https://aer/energex-2027-28-pricing-proposal", "https://energex/prices"]
    assert (status.name, status.state) == ("Energex", "found")


def test_scan_reads_the_aer_decision_and_a_blocked_page():
    sources = {
        "aer_proposal": "https://aer/{slug}-{label}-pricing-proposal",
        "dnsps": {"energex": {"aer_slug": "energex", "pages": ["https://energex/prices"]}},
    }

    def fetcher(url):
        if "aer" in url:
            return 200, aer_page("2027-03-30", "2027-04-22"), None
        return 403, None, "HTTP 403"

    [status] = scan.scan(SEED, sources, fetcher, date(2027, 5, 1))
    assert status.state == "approved"
    assert [p.state for p in status.pages] == ["approved", "blocked"]


def test_blocked_dnsps_list_their_pricing_pages():
    # #126: their pages are scanned so the issue lists them to download by hand.
    sources = json.loads(scan.SOURCES.read_text())["dnsps"]
    for code in ("energex", "essential", "powerwater"):
        assert sources[code]["pages"], code


def test_every_seeded_dnsp_has_a_source():
    sources = json.loads(scan.SOURCES.read_text())
    seeded = {d["code"] for data in scan.load_seed() for d in data.get("dnsps", [])}
    assert set(sources["dnsps"]) == seeded


# ── Issue actions ──


def status(state: str, target: scan.Target = TARGET) -> scan.DnspStatus:
    return scan.DnspStatus("energex", "Energex", state, target, [scan.PageResult("u", state)])


def open_issue(state: str, alerts: str = "", number: int = 7, label: str = "2027-28") -> dict:
    fields = f"dnsp=energex; label={label}; state={state}; alerts={alerts}"
    body = f"text\n<!-- source-scan: {fields} -->"
    return {"number": number, "title": f"Energex: {label} prices", "body": body}


def kinds(actions):
    return [a.kind for a in actions]


def test_quiet_dnsp_with_no_issue_gets_nothing():
    assert scan.plan_issue_actions([status("not found")], [], date(2027, 1, 10)) == []


def test_first_found_opens_an_issue():
    [action] = scan.plan_issue_actions([status("found")], [], date(2027, 1, 10))
    assert (action.kind, action.title) == ("open", "Energex: 2027-28 prices")
    assert action.body.startswith("No story: operations")
    assert "state=found; alerts= -->" in action.body


@pytest.mark.parametrize("state", ["proposed", "approved"])
def test_first_proposal_opens_an_issue(state):
    [action] = scan.plan_issue_actions([status(state)], [], date(2027, 1, 10))
    assert action.kind == "open"
    assert f"state={state};" in action.body


def test_blocked_alone_opens_no_issue_before_a_threshold():
    assert scan.plan_issue_actions([status("blocked")], [], date(2027, 1, 10)) == []


def test_approval_comments_as_a_status_change():
    actions = scan.plan_issue_actions(
        [status("approved")], [open_issue("proposed")], date(2027, 4, 22)
    )
    assert kinds(actions) == ["update", "comment"]
    assert "Status changed to **approved** (was proposed)" in actions[1].comment


def test_blocked_pages_are_listed_to_download_by_hand():
    aer = "https://aer/x"
    pages = [scan.PageResult(aer, "proposed", (aer,), "proposal 2027-03-30"),
             scan.page_status("https://energex/prices", None, "HTTP 403", TARGET, code=403)]
    s = scan.DnspStatus("energex", "Energex", "proposed", TARGET, pages)
    body = scan.issue_body(s, [], date(2027, 4, 1))
    assert "Download by hand" in body
    section = body.split("Download by hand", 1)[1]
    assert "https://energex/prices" in section
    assert "https://aer/x" not in section.split("<!--")[0]


def test_approved_dnsp_still_lists_its_blocked_page():
    aer = "https://aer/x"
    pages = [scan.PageResult(aer, "approved", (aer,), "decision 2027-04-22"),
             scan.page_status("https://energex/prices", None, "HTTP 403", TARGET, code=403)]
    s = scan.DnspStatus("energex", "Energex", scan.dnsp_state(pages), TARGET, pages)
    body = scan.issue_body(s, [], date(2027, 5, 1))
    assert s.state == "approved"
    assert "https://energex/prices" in body.split("Download by hand", 1)[1]


def test_no_download_section_when_nothing_is_blocked():
    body = scan.issue_body(status("found"), [], date(2027, 4, 1))
    assert "Download by hand" not in body


def test_summary_shows_a_blocked_page():
    s = scan.DnspStatus("energex", "Energex", "blocked", TARGET,
                        [scan.page_status("https://energex/prices", None, "HTTP 403", TARGET,
                                          code=403)])
    assert "download by hand" in scan.summary([s])


def test_first_threshold_opens_an_issue_even_when_not_found():
    [action] = scan.plan_issue_actions([status("not found")], [], date(2027, 4, 1))
    assert action.kind == "open"
    assert "alerts=2027-04-01 -->" in action.body


def test_unchanged_issue_is_updated_without_a_comment():
    actions = scan.plan_issue_actions(
        [status("not found")], [open_issue("not found", "2027-04-01")], date(2027, 4, 8)
    )
    assert kinds(actions) == ["update"]
    assert actions[0].number == 7


def test_status_change_comments():
    actions = scan.plan_issue_actions(
        [status("found")], [open_issue("not found", "2027-04-01")], date(2027, 4, 8)
    )
    assert kinds(actions) == ["update", "comment"]
    assert "Status changed to **found** (was not found)" in actions[1].comment


def test_passed_threshold_comments_once():
    issue = open_issue("not found", "2027-04-01")
    actions = scan.plan_issue_actions([status("not found")], [issue], date(2027, 6, 1))
    assert kinds(actions) == ["update", "comment"]
    assert "30 days" in actions[1].comment
    assert "alerts=2027-04-01,2027-06-01 -->" in actions[0].body


def test_loaded_year_closes_its_issue():
    # The DNSP's target moved on to 2028-29: the 2027-28 issue is closed, nothing opens yet.
    next_year = scan.target_for(date(2028, 7, 1))
    actions = scan.plan_issue_actions(
        [status("not found", next_year)], [open_issue("found")], date(2027, 6, 20)
    )
    assert kinds(actions) == ["close"]
    assert actions[0].comment == "Loaded: the seed holds the 2027-28 prices."


def test_overdue_dnsp_keeps_its_issue():
    # Review of 0.13.0: after the expected end, the issue is still kept and alerted on once.
    actions = scan.plan_issue_actions(
        [status("not found")], [open_issue("not found", "2027-04-01,2027-06-01,2027-06-17")],
        date(2027, 7, 8),
    )
    assert kinds(actions) == ["update"]
    assert "2027-07-01 (overdue)" in actions[0].body


def test_issue_is_found_by_dnsp_code_not_title():
    renamed = open_issue("found") | {"title": "Energex prices for next year"}
    actions = scan.plan_issue_actions([status("found")], [renamed], date(2027, 4, 8))
    assert kinds(actions) == ["update", "comment"]
    assert actions[0].number == 7


def test_a_failed_issue_write_does_not_stop_the_others():
    calls = []

    def gh(*args):
        calls.append(args[1])
        if args[1] == "create":
            raise scan.subprocess.CalledProcessError(1, "gh", stderr="label not found")

    actions = [scan.Action("open", "energex", "E", body="b"),
               scan.Action("comment", "ausgrid", "A", 3, comment="c")]
    failures = scan.apply(actions, gh=gh)
    assert calls == ["create", "comment"]
    assert failures == ["open E: label not found"]


def test_a_marker_inside_a_listed_link_is_ignored():
    # Release Validation of 0.13.0: a DNSP page link lands in the body above the scan's own
    # marker, so only the last marker, the one the scan writes, counts.
    issue = open_issue("found", "2027-04-01")
    issue["body"] = ("- https://x/<!-- source-scan: dnsp=ausgrid; label=2027-28; "
                     "state=found; alerts= -->\n" + issue["body"])
    actions = scan.plan_issue_actions([status("found")], [issue], date(2027, 4, 8))
    assert kinds(actions) == ["update"]
    assert actions[0].number == 7


def test_an_unclosed_marker_in_a_listed_link_does_not_merge_with_the_scans_own():
    # Release Validation re-check of 0.13.0, N1.
    issue = open_issue("found", "2027-04-01")
    issue["body"] = "- https://x/<!-- source-scan: dnsp=ausgrid; x=\n" + issue["body"]
    actions = scan.plan_issue_actions([status("found")], [issue], date(2027, 4, 8))
    assert kinds(actions) == ["update"]
    assert actions[0].number == 7


def test_never_two_issues_for_one_dnsp_and_year():
    actions = scan.plan_issue_actions(
        [status("found")], [open_issue("found", "2027-04-01")], date(2027, 4, 8)
    )
    assert "open" not in kinds(actions)


def test_duplicate_issue_for_the_same_year_is_closed_as_a_duplicate():
    # 0.13.0 Validation F3: it was closed as "Loaded", which was untrue.
    first, second = open_issue("found", number=7), open_issue("found", number=8)
    actions = scan.plan_issue_actions([status("found")], [first, second], date(2027, 4, 8))
    [close] = [a for a in actions if a.kind == "close"]
    assert (close.number, close.comment) == (8, "Duplicate of #7.")


# ── Rehearsal (#128) ──


def test_year_back_scans_the_year_the_seed_holds():
    sources = {"aer_proposal": "https://aer/{slug}-{label}",
               "dnsps": {"energex": {"aer_slug": "e"}}}
    calls = []

    def fetcher(url):
        calls.append(url)
        return 404, None, "HTTP 404"

    [status] = scan.scan(SEED, sources, fetcher, date(2026, 4, 1), year_back=True)
    assert calls == ["https://aer/e-2026-27"]
    assert (status.target.label, status.target.expiry) == ("2026-27", date(2026, 7, 1))


def test_rehearsal_titles_are_marked():
    [action] = scan.plan_issue_actions([status("proposed")], [], date(2027, 1, 10),
                                       title_prefix="[Rehearsal] ")
    assert action.title == "[Rehearsal] Energex: 2027-28 prices"


def test_apply_opens_with_the_given_label():
    calls = []
    scan.apply([scan.Action("open", "energex", "t", body="b")], gh=lambda *a: calls.append(a),
               label="source-scan-rehearsal")
    assert calls[0][-2:] == ("--label", "source-scan-rehearsal")


def run_main(monkeypatch, argv):
    """main with the scan and gh stubbed: returns the scan's arguments and the gh calls."""
    seen, calls = {}, []

    def fake_scan(seed_files, sources, today=None, year_back=False):
        seen.update(today=today, year_back=year_back)
        return [status("proposed")]

    def fake_gh(*args):
        calls.append(args)
        return "[]" if args[:2] == ("issue", "list") else ""

    monkeypatch.setattr(scan, "scan", fake_scan)
    monkeypatch.setattr(scan, "_gh", fake_gh)
    monkeypatch.setattr(scan, "apply", lambda actions, label=scan.LABEL: [
        fake_gh("issue", "create", "--title", a.title, "--label", label) for a in actions] and [])
    assert scan.main(argv, today=date(2026, 12, 24)) == 0
    return seen, calls


def test_rehearsal_reads_and_writes_only_rehearsal_issues(monkeypatch):
    _, calls = run_main(monkeypatch, ["--rehearsal"])
    assert calls[0][:3] == ("label", "create", "source-scan-rehearsal")
    assert calls[1][:4] == ("issue", "list", "--label", "source-scan-rehearsal")
    assert calls[2] == ("issue", "create", "--title", "[Rehearsal] Energex: 2027-28 prices",
                        "--label", "source-scan-rehearsal")


def test_a_normal_run_uses_the_real_label(monkeypatch):
    _, calls = run_main(monkeypatch, [])
    assert calls[1][:4] == ("issue", "list", "--label", "source-scan")
    assert calls[2] == ("issue", "create", "--title", "Energex: 2027-28 prices",
                        "--label", "source-scan")


def test_as_of_and_year_back_reach_the_scan(monkeypatch):
    seen, _ = run_main(monkeypatch, ["--as-of", "2026-04-01", "--year-back", "--dry-run"])
    assert seen == {"today": date(2026, 4, 1), "year_back": True}


def test_without_as_of_the_scan_runs_as_today(monkeypatch):
    seen, _ = run_main(monkeypatch, ["--dry-run"])
    assert seen == {"today": date(2026, 12, 24), "year_back": False}


def test_aer_proposal_dated_after_today_is_not_found():
    # A rehearsal run as an earlier date must not see a proposal not yet made (#128).
    result = scan.aer_status("u", 200, aer_page("2027-05-07"), None, date(2027, 4, 1))
    assert (result.state, result.reason) == ("not found", "proposal 2027-05-07 is later")


def test_a_failed_gh_read_exits_with_gh_s_message(monkeypatch, capsys):
    import subprocess

    def failing_gh(*args):
        raise subprocess.CalledProcessError(4, ["gh", *args], stderr="gh auth login first\n")

    monkeypatch.setattr(scan, "scan", lambda *a, **k: [status("proposed")])
    monkeypatch.setattr(scan, "_gh", failing_gh)
    assert scan.main(["--rehearsal"], today=date(2026, 12, 24)) == 1
    out = capsys.readouterr().out
    assert "::error title=source scan::gh label create failed: gh auth login first" in out


@pytest.mark.parametrize("flags", [["--as-of", "2026-04-01"], ["--year-back"]])
def test_a_shifted_run_on_the_real_issues_is_refused(monkeypatch, flags):
    # #142: a run as another date or year must never write the real source-scan issues.
    seen, calls = {}, []
    monkeypatch.setattr(scan, "scan", lambda *a, **k: seen.setdefault("ran", True) and [])
    monkeypatch.setattr(scan, "_gh", lambda *a: calls.append(a) or "[]")
    with pytest.raises(SystemExit) as exit_info:
        scan.main(flags, today=date(2026, 12, 24))
    assert exit_info.value.code == 2
    assert seen == {} and calls == []


@pytest.mark.parametrize("extra", [["--rehearsal"], ["--dry-run"]])
def test_a_shifted_run_is_allowed_in_a_rehearsal_or_dry_run(monkeypatch, extra):
    seen, _ = run_main(monkeypatch, ["--as-of", "2026-04-01", "--year-back", *extra])
    assert seen == {"today": date(2026, 4, 1), "year_back": True}
