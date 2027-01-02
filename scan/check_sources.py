"""Track each DNSP's next-year prices and alert before the current ones expire (#23, #61).

Run weekly by `.github/workflows/source-scan.yml`. For each seeded DNSP it checks the AER
pricing proposal page (proposed or approved, #126) and the DNSP's own pricing pages for the
next financial year, lists the pages that refuse automated requests to download by hand, and
keeps one GitHub issue per DNSP and year up to date. Each DNSP's year follows its own seed:
the earliest expected end among its tariffs' newest versions, overdue or not. Stdlib only; a
fetch error is a status, and a failed issue write is reported without stopping the others.

Usage: python -m scan.check_sources [--dry-run] [--rehearsal] [--as-of YYYY-MM-DD] [--year-back]

--as-of and --year-back need --rehearsal or --dry-run (#128, #142).
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SEED_DIR = ROOT / "seed"
SOURCES = Path(__file__).resolve().parent / "sources.json"
LABEL = "source-scan"
REHEARSAL_LABEL = "source-scan-rehearsal"  # #128: kept apart from the real issues
REHEARSAL_PREFIX = "[Rehearsal] "
# The AER's site holds a request open when the agent string carries a URL (2026-12-24).
USER_AGENT = "oec-tariff-service source scan"
PRICE_WORDS = re.compile(r"pric|tariff", re.IGNORECASE)
MARKER = re.compile(r"<!-- source-scan: (?P<fields>[^<>]*?) -->")
# The schedule's dates are Brisbane's: the cron runs at 07:00 there, 21:00 UTC the day before.
CLOCK = ZoneInfo("Australia/Brisbane")
# A DNSP's status is the first of these that any of its pages holds (#126).
STATES = ("approved", "proposed", "found", "blocked", "unreachable", "not found")
OPENS_ISSUE = {"approved", "proposed", "found"}
BLOCKED_REASON = "HTTP 403, the site refuses automated requests: download by hand"


@dataclass(frozen=True)
class Target:
    """The date the current prices are expected to end, and the next year's labels."""

    expiry: date
    label: str  # "2027-28"
    pattern: re.Pattern


@dataclass(frozen=True)
class PageResult:
    url: str
    state: str  # one of STATES
    links: tuple[str, ...] = ()
    reason: str | None = None  # the failure, or the AER milestone date


@dataclass
class DnspStatus:
    code: str
    name: str
    state: str  # one of STATES
    target: Target
    pages: list[PageResult] = field(default_factory=list)


@dataclass(frozen=True)
class Action:
    kind: str  # open, update, comment, close
    code: str
    title: str
    number: int | None = None
    body: str | None = None
    comment: str | None = None


# ── Seed and target year ──


def load_seed(seed_dir: Path = SEED_DIR) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(seed_dir.glob("*.json"))]


def target_for(expiry: date) -> Target:
    """The labels of the financial year starting at `expiry`."""
    start = expiry.year if expiry.month >= 7 else expiry.year - 1
    short = f"{(start + 1) % 100:02d}"
    pattern = re.compile(
        rf"(?<!\d){start}\s*[-\u2013/_]\s*(?:{short}|{start + 1})(?!\d)"
        rf"|(?<![A-Za-z])FY[\s_]?{short}(?!\d)",
        re.IGNORECASE,
    )
    return Target(expiry, f"{start}-{short}", pattern)


def dnsp_target(seed_files: list[dict], code: str) -> Target | None:
    """The DNSP's next year: the earliest expected end among its tariffs' newest versions.

    It moves on once every tariff has a later version, which is how a loaded year shows. A
    tariff whose newest version has an end is withdrawn, so it waits for no new prices.
    """
    newest: dict[str, dict] = {}
    for data in seed_files:
        for t in data.get("tariffs", []):
            if t["dnsp"] != code:
                continue
            current = newest.get(t["code"])
            if current is None or t["effective_from"] > current["effective_from"]:
                newest[t["code"]] = t
    ends = sorted(
        t["prices_expected_until"]
        for t in newest.values()
        if t.get("prices_expected_until") and not t.get("effective_to")
    )
    return target_for(date.fromisoformat(ends[0])) if ends else None


def thresholds(expiry: date) -> list[date]:
    """Alert dates: 3 months, 1 month and 14 days before expiry (#61)."""

    def months_before(n: int) -> date:
        month = expiry.month - n
        year = expiry.year + (month - 1) // 12
        month = (month - 1) % 12 + 1
        day = min(expiry.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)

    return [months_before(3), months_before(1), expiry - timedelta(days=14)]


# ── Pages ──


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text = ""

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href") or ""
            self._text = ""

    def handle_data(self, data):
        if self._href is not None:
            self._text += data

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(self._text.split())))
            self._href = None


def page_status(
    url: str, html: str | None, error: str | None, target: Target, code: int | None = None
) -> PageResult:
    """found, not found, blocked (403) or unreachable for one DNSP pricing page."""
    if code == 403:
        return PageResult(url, "blocked", reason=BLOCKED_REASON)
    if html is None:
        return PageResult(url, "unreachable", reason=error or "no response")
    parser = _Links()
    parser.feed(html)
    if not parser.links:
        return PageResult(url, "unreachable", reason="no links in the page")
    found = tuple(
        dict.fromkeys(
            href
            for href, text in parser.links
            if target.pattern.search(f"{href} {text}") and PRICE_WORDS.search(f"{href} {text}")
        )
    )
    return PageResult(url, "found", found) if found else PageResult(url, "not found")


class _Milestones(HTMLParser):
    """The AER page's sidebar: each milestone's title and the date in its own date box.

    The title and the date box each end at their own closing div, so a later <time> on the
    page is never read as a milestone's date (review of #126).
    """

    def __init__(self) -> None:
        super().__init__()
        self.dates: dict[str, date] = {}
        self._depth = 0
        self._title_depth: int | None = None
        self._date_depth: int | None = None
        self._text = ""
        self._title: str | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            self._depth += 1
            classes = (attrs.get("class") or "").split()
            if "milestones__item" in classes:
                self._title = None
            elif "milestones__title" in classes:
                self._title_depth, self._text = self._depth, ""
            elif "milestones__date" in classes:
                self._date_depth = self._depth
        elif tag == "time" and self._date_depth is not None and self._title:
            try:
                moment = datetime.fromisoformat(attrs.get("datetime") or "")
            except ValueError:
                return
            if moment.tzinfo is not None:
                moment = moment.astimezone(CLOCK)
            self.dates.setdefault(self._title, moment.date())

    def handle_data(self, data):
        if self._title_depth is not None:
            self._text += data

    def handle_endtag(self, tag):
        if tag != "div":
            return
        if self._depth == self._title_depth:
            self._title, self._title_depth = " ".join(self._text.split()), None
        elif self._depth == self._date_depth:
            self._title, self._date_depth = None, None
        self._depth -= 1


def aer_milestones(html: str) -> dict[str, date]:
    """{"Proposal": date, "Decision": date} from the AER proposal page; a milestone with no
    date is left out."""
    parser = _Milestones()
    parser.feed(html)
    return parser.dates


def aer_status(
    url: str, code: int | None, html: str | None, error: str | None, today: date
) -> PageResult:
    """The AER proposal page: approved once its Decision is dated on or before today, proposed
    when it holds a Proposal milestone; 404 not found; anything else unreachable (#126)."""
    if code == 200:
        milestones = aer_milestones(html or "")
        decision = milestones.get("Decision")
        if decision and decision <= today:
            return PageResult(url, "approved", (url,), f"decision {decision.isoformat()}")
        proposal = milestones.get("Proposal")
        if proposal is None:
            return PageResult(url, "unreachable", reason="no Proposal milestone in the page")
        if proposal > today:  # only a run as an earlier date sees this (#128)
            return PageResult(url, "not found", reason=f"proposal {proposal.isoformat()} is later")
        return PageResult(url, "proposed", (url,), f"proposal {proposal.isoformat()}")
    if code == 404:
        return PageResult(url, "not found")
    return PageResult(url, "unreachable", reason=error or f"HTTP {code}")


def dnsp_state(pages: list[PageResult]) -> str:
    held = {p.state for p in pages}
    return next((state for state in STATES if state in held), "not found")


# ── Issues ──


def issue_title(name: str, target: Target) -> str:
    return f"{name}: {target.label} prices"


def issue_body(status: DnspStatus, alerts: list[date], today: date) -> str:
    target = status.target
    overdue = " (overdue)" if today >= target.expiry else ""
    lines = [
        "No story: operations",
        "",
        f"Current prices are expected to end {target.expiry.isoformat()}{overdue}. "
        f"Status on {today.isoformat()}: **{status.state}**.",
        "",
    ]
    for page in status.pages:
        detail = page.reason or ", ".join(page.links) or ""
        lines.append(f"- {page.url}: {page.state}" + (f" ({detail})" if detail else ""))
    blocked = [page.url for page in status.pages if page.state == "blocked"]
    if blocked:
        lines += [
            "",
            "**Download by hand.** These pages refuse automated requests. Open each in a "
            "browser, look for the next year's price list, and capture it into the knowledge "
            "base:",
            "",
            *(f"- {url}" for url in blocked),
        ]
    lines += [
        "",
        "To load: capture the price list, add the new version rows to the seed (the old "
        "version needs no end date), and open a PR; CI lists every seed error.",
        "",
        f"<!-- source-scan: dnsp={status.code}; label={target.label}; state={status.state}; "
        f"alerts={','.join(d.isoformat() for d in alerts)} -->",
    ]
    return "\n".join(lines)


def _marker(body: str) -> dict[str, str]:
    """The fields of the last marker: the scan writes its own at the end of the body, below
    any link copied from a DNSP page."""
    matches = list(MARKER.finditer(body or ""))
    if not matches:
        return {}
    match = matches[-1]
    pairs = (item.split("=", 1) for item in match["fields"].split("; ") if "=" in item)
    return {key.strip(): value.strip() for key, value in pairs}


def plan_issue_actions(
    statuses: list[DnspStatus], open_issues: list[dict], today: date, title_prefix: str = ""
) -> list[Action]:
    """The issue changes this run makes: open, update, comment or close.

    A DNSP's open issues are found by the code in their marker. One for an earlier year than
    the DNSP's target is closed as loaded; the target only moves once the seed holds it.
    """
    actions: list[Action] = []
    for status in statuses:
        target = status.target
        title = title_prefix + issue_title(status.name, target)
        issue = None
        for candidate in open_issues:
            marker = _marker(candidate["body"])
            if marker.get("dnsp") != status.code:
                continue
            if marker.get("label") == target.label and issue is None:
                issue = candidate
            elif marker.get("label") == target.label:
                actions.append(Action("close", status.code, candidate["title"],
                                      candidate["number"],
                                      comment=f"Duplicate of #{issue['number']}."))
            else:
                label = marker.get("label", "earlier")
                actions.append(Action("close", status.code, candidate["title"],
                                      candidate["number"],
                                      comment=f"Loaded: the seed holds the {label} prices."))
        passed = [d for d in thresholds(target.expiry) if d <= today]
        body = issue_body(status, passed, today)
        if issue is None:
            if status.state in OPENS_ISSUE or passed:
                actions.append(Action("open", status.code, title, body=body))
            continue
        actions.append(Action("update", status.code, title, issue["number"], body=body))
        marker = _marker(issue["body"])
        alerted = set(marker.get("alerts", "").split(","))
        notes = []
        if marker.get("state") != status.state:
            notes.append(f"Status changed to **{status.state}** (was {marker.get('state')}).")
        if any(alert.isoformat() not in alerted for alert in passed):
            days = (target.expiry - today).days
            when = (f"are expected to end in {days} days" if days > 0
                    else f"were expected to end on {target.expiry.isoformat()}")
            notes.append(f"Alert: current prices {when}.")
        if notes:
            actions.append(Action("comment", status.code, title, issue["number"],
                                  comment=" ".join(notes)))
    return actions


# ── Running ──


def fetch(url: str) -> tuple[int | None, str | None, str | None]:
    """(HTTP status, HTML, error) for a URL; never raises."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read().decode("utf-8", "replace"), None
    except urllib.error.HTTPError as error:
        return error.code, None, f"HTTP {error.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return None, None, str(getattr(error, "reason", error))


def year_before(target: Target) -> Target:
    """The year before: a rehearsal scans the year the seed already holds (#128)."""
    expiry = target.expiry
    day = min(expiry.day, calendar.monthrange(expiry.year - 1, expiry.month)[1])
    return target_for(date(expiry.year - 1, expiry.month, day))


def scan(
    seed_files: list[dict], sources: dict, fetcher=fetch, today: date | None = None,
    year_back: bool = False,
) -> list[DnspStatus]:
    today = today or brisbane_today()
    names = {d["code"]: d["name"] for data in seed_files for d in data.get("dnsps", [])}
    statuses = []
    for code, source in sources["dnsps"].items():
        target = dnsp_target(seed_files, code)
        if target is None:
            continue
        if year_back:
            target = year_before(target)
        url = sources["aer_proposal"].format(slug=source["aer_slug"], label=target.label)
        status_code, html, error = fetcher(url)
        pages = [aer_status(url, status_code, html, error, today)]
        for page in source.get("pages", []):
            status_code, html, error = fetcher(page)
            pages.append(page_status(page, html, error, target, status_code))
        statuses.append(DnspStatus(code, names.get(code, code), dnsp_state(pages), target, pages))
    return statuses


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def apply(actions: list[Action], gh=_gh, label: str = LABEL) -> list[str]:
    """Make each issue change; return the ones that failed, having tried every one."""
    failures = []
    for action in actions:
        if action.kind == "open":
            args = ["issue", "create", "--title", action.title, "--body", action.body,
                    "--label", label]
        elif action.kind == "update":
            args = ["issue", "edit", str(action.number), "--body", action.body]
        elif action.kind == "comment":
            args = ["issue", "comment", str(action.number), "--body", action.comment]
        else:
            args = ["issue", "close", str(action.number), "--comment", action.comment]
        try:
            gh(*args)
        except (subprocess.CalledProcessError, OSError) as error:
            detail = getattr(error, "stderr", None) or str(error)
            failures.append(f"{action.kind} {action.title}: {detail.strip()}")
    return failures


def summary(statuses: list[DnspStatus]) -> str:
    rows = ["### Source scan", "", "| DNSP | Year | Expected end | Status | Detail |",
            "|---|---|---|---|---|"]
    for s in statuses:
        detail = "; ".join(
            f"{p.url}: {p.reason or ', '.join(p.links) or p.state}" for p in s.pages
        ).replace("|", "\\|")
        rows.append(f"| {s.name} | {s.target.label} | {s.target.expiry} | {s.state} | {detail} |")
    return "\n".join(rows) + "\n"


def brisbane_today() -> date:
    return datetime.now(CLOCK).date()


def main(argv: list[str] | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print actions; change nothing")
    parser.add_argument("--rehearsal", action="store_true",
                        help=f"read and write only {REHEARSAL_LABEL} issues, "
                        f"titled {REHEARSAL_PREFIX!r}")
    parser.add_argument("--as-of", type=date.fromisoformat, metavar="YYYY-MM-DD",
                        help="run as this date (default: today in Brisbane)")
    parser.add_argument("--year-back", action="store_true",
                        help="scan the year before each DNSP's next year: the one the seed holds")
    args = parser.parse_args(argv)
    if (args.as_of or args.year_back) and not (args.rehearsal or args.dry_run):
        # #142: a run as another date or year would close or mis-alert the real issues.
        parser.error("--as-of and --year-back need --rehearsal or --dry-run")
    today = args.as_of or today or brisbane_today()
    label = REHEARSAL_LABEL if args.rehearsal else LABEL
    prefix = REHEARSAL_PREFIX if args.rehearsal else ""
    seed_files = load_seed()
    statuses = scan(seed_files, json.loads(SOURCES.read_text()), today=today,
                    year_back=args.year_back)
    table = summary(statuses)
    print(table)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write(table)
    if args.dry_run:
        open_issues: list[dict] = []
    else:
        try:
            _gh("label", "create", label, "--force", "--color", "c5def5",
                "--description", "Opened and kept by the scheduled DNSP source scan"
                if label == LABEL else "A manual rehearsal of the DNSP source scan (#128)")
            open_issues = json.loads(
                _gh("issue", "list", "--label", label, "--state", "open",
                    "--json", "number,title,body", "--limit", "100")
            )
        except (subprocess.CalledProcessError, OSError) as error:
            command = " ".join(getattr(error, "cmd", ["gh"])[:3])
            detail = getattr(error, "stderr", None) or str(error)
            print(f"::error title=source scan::{command} failed: {detail.strip()}")
            return 1

    actions = plan_issue_actions(statuses, open_issues, today, prefix)
    for action in actions:
        print(f"{action.kind}: {action.title}" + (f" #{action.number}" if action.number else ""))
    if args.dry_run:
        return 0
    failures = apply(actions, label=label)
    for failure in failures:
        print(f"::error title=source scan::{failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
