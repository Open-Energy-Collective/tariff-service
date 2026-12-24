"""Track each DNSP's next-year prices and alert before the current ones expire (#23, #61).

Run weekly by `.github/workflows/source-scan.yml`. For each seeded DNSP it checks the AER
pricing proposal address and the DNSP's own pricing pages for the next financial year, and
keeps one GitHub issue per DNSP and year up to date. Stdlib only; a fetch error is a status,
never a failure.

Usage: python -m scan.check_sources [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED_DIR = ROOT / "seed"
SOURCES = Path(__file__).resolve().parent / "sources.json"
LABEL = "source-scan"
# The AER's site holds a request open when the agent string carries a URL (2026-12-24).
USER_AGENT = "oec-tariff-service source scan"
PRICE_WORDS = re.compile(r"pric|tariff", re.IGNORECASE)
MARKER = re.compile(r"<!-- source-scan: state=(?P<state>[^;]*); alerts=(?P<alerts>[^ ]*) -->")


@dataclass(frozen=True)
class Target:
    """The date the current prices are expected to end, and the next year's labels."""

    expiry: date
    label: str  # "2027-28"
    pattern: re.Pattern


@dataclass(frozen=True)
class PageResult:
    url: str
    state: str  # found, not found, unreachable
    links: tuple[str, ...] = ()
    reason: str | None = None


@dataclass
class DnspStatus:
    code: str
    name: str
    state: str  # loaded, found, not found, unreachable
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


def target_year(seed_files: list[dict], today: date) -> Target | None:
    """The earliest prices_expected_until on or after today, and its year's labels."""
    dates = sorted(
        date.fromisoformat(t["prices_expected_until"])
        for data in seed_files
        for t in data.get("tariffs", [])
        if t.get("prices_expected_until") and t["prices_expected_until"] >= today.isoformat()
    )
    if not dates:
        return None
    expiry = dates[0]
    start = expiry.year if expiry.month >= 7 else expiry.year - 1
    short = f"{(start + 1) % 100:02d}"
    pattern = re.compile(
        rf"(?<!\d){start}\s*[-\u2013/]\s*(?:{short}|{start + 1})(?!\d)|\bFY\s?{short}(?!\d)",
        re.IGNORECASE,
    )
    return Target(expiry, f"{start}-{short}", pattern)


def thresholds(expiry: date) -> list[date]:
    """Alert dates: 3 months, 1 month and 14 days before expiry (#61)."""

    def months_before(n: int) -> date:
        month = expiry.month - n
        year = expiry.year + (month - 1) // 12
        month = (month - 1) % 12 + 1
        return expiry.replace(year=year, month=month)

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


def page_status(url: str, html: str | None, error: str | None, target: Target) -> PageResult:
    """found, not found or unreachable for one DNSP pricing page."""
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


def aer_status(url: str, code: int | None, error: str | None) -> PageResult:
    """The AER proposal address: 200 found, 404 not found, anything else unreachable."""
    if code == 200:
        return PageResult(url, "found", (url,))
    if code == 404:
        return PageResult(url, "not found")
    return PageResult(url, "unreachable", reason=error or f"HTTP {code}")


def is_loaded(seed_files: list[dict], code: str, expiry: date) -> bool:
    """No tariff of the DNSP has a newest version expiring on or before `expiry`."""
    newest: dict[str, dict] = {}
    for data in seed_files:
        for t in data.get("tariffs", []):
            if t["dnsp"] != code:
                continue
            current = newest.get(t["code"])
            if current is None or t["effective_from"] > current["effective_from"]:
                newest[t["code"]] = t
    return bool(newest) and all(
        (t.get("prices_expected_until") or "9999") > expiry.isoformat() for t in newest.values()
    )


def dnsp_status(
    code: str, name: str, seed_files: list[dict], target: Target, pages: list[PageResult]
) -> DnspStatus:
    if is_loaded(seed_files, code, target.expiry):
        state = "loaded"
    elif any(p.state == "found" for p in pages):
        state = "found"
    elif any(p.state == "unreachable" for p in pages):
        state = "unreachable"
    else:
        state = "not found"
    return DnspStatus(code, name, state, pages)


# ── Issues ──


def issue_title(name: str, target: Target) -> str:
    return f"{name}: {target.label} prices"


def issue_body(status: DnspStatus, target: Target, alerts: list[date], today: date) -> str:
    lines = [
        "No story: operations",
        "",
        f"Current prices are expected to end {target.expiry.isoformat()}. "
        f"Status on {today.isoformat()}: **{status.state}**.",
        "",
    ]
    for page in status.pages:
        detail = page.reason or ", ".join(page.links) or ""
        lines.append(f"- {page.url}: {page.state}" + (f" ({detail})" if detail else ""))
    lines += [
        "",
        "To load: capture the price list, add the new version rows to the seed (the old "
        "version needs no end date), and open a PR; CI lists every seed error.",
        "",
        f"<!-- source-scan: state={status.state}; "
        f"alerts={','.join(d.isoformat() for d in alerts)} -->",
    ]
    return "\n".join(lines)


def _marker(body: str) -> tuple[str | None, set[str]]:
    match = MARKER.search(body or "")
    if not match:
        return None, set()
    return match["state"], {a for a in match["alerts"].split(",") if a}


def plan_issue_actions(
    statuses: list[DnspStatus], open_issues: list[dict], target: Target, today: date
) -> list[Action]:
    """The issue changes this run makes: open, update, comment or close."""
    passed = [d for d in thresholds(target.expiry) if d <= today]
    by_title = {issue["title"]: issue for issue in open_issues}
    actions: list[Action] = []
    for status in statuses:
        title = issue_title(status.name, target)
        issue = by_title.get(title)
        if status.state == "loaded":
            if issue:
                actions.append(
                    Action("close", status.code, title, issue["number"],
                           comment=f"Loaded: the seed holds the {target.label} prices.")
                )
            continue
        body = issue_body(status, target, passed, today)
        if issue is None:
            if status.state == "found" or passed:
                actions.append(Action("open", status.code, title, body=body))
            continue
        actions.append(Action("update", status.code, title, issue["number"], body=body))
        state, alerted = _marker(issue["body"])
        notes = []
        if state != status.state:
            notes.append(f"Status changed to **{status.state}** (was {state}).")
        for alert in passed:
            if alert.isoformat() not in alerted:
                days = (target.expiry - today).days
                notes.append(f"Alert: current prices are expected to end in {days} days.")
                break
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


def scan(
    seed_files: list[dict], sources: dict, target: Target, fetcher=fetch
) -> list[DnspStatus]:
    names = {d["code"]: d["name"] for data in seed_files for d in data.get("dnsps", [])}
    statuses = []
    for code, source in sources["dnsps"].items():
        url = sources["aer_proposal"].format(slug=source["aer_slug"], label=target.label)
        status_code, _, error = fetcher(url)
        pages = [aer_status(url, status_code, error)]
        for page in source.get("pages", []):
            _, html, error = fetcher(page)
            pages.append(page_status(page, html, error, target))
        statuses.append(dnsp_status(code, names.get(code, code), seed_files, target, pages))
    return statuses


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def apply(actions: list[Action]) -> None:
    for action in actions:
        if action.kind == "open":
            _gh("issue", "create", "--title", action.title, "--body", action.body,
                "--label", LABEL)
        elif action.kind == "update":
            _gh("issue", "edit", str(action.number), "--body", action.body)
        elif action.kind == "comment":
            _gh("issue", "comment", str(action.number), "--body", action.comment)
        elif action.kind == "close":
            _gh("issue", "close", str(action.number), "--comment", action.comment)


def summary(statuses: list[DnspStatus], target: Target) -> str:
    rows = [f"### Source scan: {target.label} prices (expected end {target.expiry})", "",
            "| DNSP | Status | Detail |", "|---|---|---|"]
    for s in statuses:
        detail = "; ".join(
            f"{p.url}: {p.reason or ', '.join(p.links) or p.state}" for p in s.pages
        ).replace("|", "\\|")
        rows.append(f"| {s.name} | {s.state} | {detail} |")
    return "\n".join(rows) + "\n"


def main(argv: list[str] | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print actions; change nothing")
    args = parser.parse_args(argv)
    today = today or date.today()
    seed_files = load_seed()
    target = target_year(seed_files, today)
    if target is None:
        print("No prices_expected_until on or after today: nothing to scan.")
        return 0
    statuses = scan(seed_files, json.loads(SOURCES.read_text()), target)
    table = summary(statuses, target)
    print(table)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write(table)
    if args.dry_run:
        open_issues: list[dict] = []
    else:
        open_issues = json.loads(
            _gh("issue", "list", "--label", LABEL, "--state", "open",
                "--json", "number,title,body", "--limit", "100")
        )
    actions = plan_issue_actions(statuses, open_issues, target, today)
    for action in actions:
        print(f"{action.kind}: {action.title}" + (f" #{action.number}" if action.number else ""))
    if not args.dry_run:
        apply(actions)
    return 0


if __name__ == "__main__":
    sys.exit(main())
