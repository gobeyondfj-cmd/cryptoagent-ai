#!/usr/bin/env python3
"""CryptoAgent AI — Package monitoring dashboard.

Checks PyPI download stats, GitHub issues/stars, and package health.
Run periodically to track adoption and feedback.

Usage:
    python scripts/monitor.py
    python scripts/monitor.py --json          # Machine-readable output
    python scripts/monitor.py --watch 3600    # Re-check every hour
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from typing import Any
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

PACKAGE = "cryptoagent-ai"
GITHUB_REPO = "gobeyondfj-cmd/cryptoagent-ai"
PYPI_API = f"https://pypi.org/pypi/{PACKAGE}/json"
PYPISTATS_API = f"https://pypistats.org/api/packages/{PACKAGE}"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_REPO}"


def _fetch_json(url: str, timeout: int = 10) -> dict | None:
    """Fetch JSON from a URL, return None on failure."""
    try:
        req = Request(url, headers={"User-Agent": "cryptoagent-monitor/1.0"})
        with urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except (HTTPError, URLError, json.JSONDecodeError, TimeoutError) as e:
        return None


# ── PyPI Stats ────────────────────────────────────────────────

def get_pypi_info() -> dict[str, Any]:
    """Get package metadata from PyPI."""
    data = _fetch_json(PYPI_API)
    if not data:
        return {"error": "Could not reach PyPI API"}

    info = data["info"]
    releases = data.get("releases", {})

    # Count total versions and files
    versions = sorted(releases.keys())
    latest = info.get("version", "unknown")

    # Get upload date of latest version
    latest_files = releases.get(latest, [])
    upload_date = ""
    if latest_files:
        upload_date = latest_files[0].get("upload_time_iso_8601", "")

    return {
        "name": info.get("name"),
        "latest_version": latest,
        "versions": versions,
        "version_count": len(versions),
        "summary": info.get("summary", ""),
        "license": info.get("license", ""),
        "python_requires": info.get("requires_python", ""),
        "author_email": info.get("author_email", ""),
        "latest_upload": upload_date,
        "project_urls": info.get("project_urls", {}),
        "keywords": info.get("keywords", ""),
    }


def get_download_stats() -> dict[str, Any]:
    """Get download statistics from pypistats.org."""
    result: dict[str, Any] = {}

    # Recent downloads
    recent = _fetch_json(f"{PYPISTATS_API}/recent")
    if recent and "data" in recent:
        result["recent"] = recent["data"]
    else:
        result["recent"] = {"note": "Stats not yet available (new package, takes ~48h)"}

    # Overall downloads
    overall = _fetch_json(f"{PYPISTATS_API}/overall?mirrors=true")
    if overall and "data" in overall:
        total = sum(entry.get("downloads", 0) for entry in overall["data"])
        result["total_downloads"] = total
        result["daily_breakdown"] = overall["data"][-7:]  # Last 7 days
    else:
        result["total_downloads"] = "pending"

    # By Python version
    pyver = _fetch_json(f"{PYPISTATS_API}/python_minor")
    if pyver and "data" in pyver:
        by_version: dict[str, int] = {}
        for entry in pyver["data"]:
            ver = entry.get("category", "unknown")
            by_version[ver] = by_version.get(ver, 0) + entry.get("downloads", 0)
        result["by_python_version"] = dict(sorted(by_version.items(), reverse=True, key=lambda x: x[1]))
    else:
        result["by_python_version"] = "pending"

    # By system
    system = _fetch_json(f"{PYPISTATS_API}/system")
    if system and "data" in system:
        by_os: dict[str, int] = {}
        for entry in system["data"]:
            os_name = entry.get("category", "unknown")
            by_os[os_name] = by_os.get(os_name, 0) + entry.get("downloads", 0)
        result["by_os"] = dict(sorted(by_os.items(), reverse=True, key=lambda x: x[1]))

    return result


# ── GitHub Stats ──────────────────────────────────────────────

def get_github_info() -> dict[str, Any]:
    """Get GitHub repo stats."""
    data = _fetch_json(GITHUB_API)
    if not data:
        return {"note": "GitHub repo not accessible or not yet created"}

    return {
        "stars": data.get("stargazers_count", 0),
        "forks": data.get("forks_count", 0),
        "open_issues": data.get("open_issues_count", 0),
        "watchers": data.get("subscribers_count", 0),
        "language": data.get("language", ""),
        "created_at": data.get("created_at", ""),
        "updated_at": data.get("updated_at", ""),
        "description": data.get("description", ""),
    }


def get_github_issues() -> list[dict[str, Any]]:
    """Get open GitHub issues (feedback)."""
    data = _fetch_json(f"{GITHUB_API}/issues?state=open&per_page=20")
    if not data or not isinstance(data, list):
        return []

    issues = []
    for issue in data:
        issues.append({
            "number": issue.get("number"),
            "title": issue.get("title", ""),
            "state": issue.get("state", ""),
            "labels": [l.get("name", "") for l in issue.get("labels", [])],
            "created_at": issue.get("created_at", ""),
            "comments": issue.get("comments", 0),
            "url": issue.get("html_url", ""),
            "is_pr": "pull_request" in issue,
        })
    return issues


# ── Display ───────────────────────────────────────────────────

def print_report(as_json: bool = False) -> dict[str, Any]:
    """Gather all stats and print a report."""
    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "package": PACKAGE,
        "pypi": get_pypi_info(),
        "downloads": get_download_stats(),
        "github": get_github_info(),
        "github_issues": get_github_issues(),
    }

    if as_json:
        print(json.dumps(report, indent=2, default=str))
        return report

    # Pretty print
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"\n{'='*60}")
    print(f"  CryptoAgent AI — Package Monitor")
    print(f"  {now}")
    print(f"{'='*60}\n")

    # PyPI
    pypi = report["pypi"]
    if "error" not in pypi:
        print(f"  Package:  {pypi['name']}")
        print(f"  Version:  {pypi['latest_version']}")
        print(f"  Versions: {', '.join(pypi['versions'])}")
        print(f"  Uploaded: {pypi['latest_upload']}")
        print(f"  Python:   {pypi['python_requires']}")
        print(f"  License:  {pypi['license']}")
    else:
        print(f"  PyPI: {pypi['error']}")
    print()

    # Downloads
    dl = report["downloads"]
    print("  Downloads")
    print("  ---------")
    if isinstance(dl.get("recent"), dict) and "last_day" in dl["recent"]:
        print(f"    Last day:   {dl['recent'].get('last_day', '?'):,}")
        print(f"    Last week:  {dl['recent'].get('last_week', '?'):,}")
        print(f"    Last month: {dl['recent'].get('last_month', '?'):,}")
    else:
        print("    Stats not yet available (new package — PyPI stats take ~48h to index)")

    if isinstance(dl.get("total_downloads"), int):
        print(f"    Total:      {dl['total_downloads']:,}")

    if isinstance(dl.get("by_python_version"), dict):
        print(f"\n    By Python version:")
        for ver, count in list(dl["by_python_version"].items())[:5]:
            print(f"      Python {ver}: {count:,}")

    if isinstance(dl.get("by_os"), dict):
        print(f"\n    By OS:")
        for os_name, count in list(dl["by_os"].items())[:5]:
            print(f"      {os_name or 'unknown'}: {count:,}")
    print()

    # GitHub
    gh = report["github"]
    print("  GitHub")
    print("  ------")
    if "stars" in gh:
        print(f"    Stars:       {gh['stars']}")
        print(f"    Forks:       {gh['forks']}")
        print(f"    Open Issues: {gh['open_issues']}")
        print(f"    Watchers:    {gh['watchers']}")
    else:
        print(f"    {gh.get('note', 'Not available')}")
    print()

    # Issues
    issues = report["github_issues"]
    if issues:
        print("  Open Issues / PRs")
        print("  -----------------")
        for issue in issues:
            kind = "PR" if issue["is_pr"] else "Issue"
            labels = ", ".join(issue["labels"]) if issue["labels"] else ""
            label_str = f" [{labels}]" if labels else ""
            print(f"    #{issue['number']} ({kind}) {issue['title']}{label_str}")
            if issue["comments"] > 0:
                print(f"       {issue['comments']} comment(s)")
        print()
    else:
        print("  No open issues or PRs.\n")

    # Action items
    print("  Suggested Actions")
    print("  -----------------")
    actions = _suggest_actions(report)
    if actions:
        for i, action in enumerate(actions, 1):
            print(f"    {i}. {action}")
    else:
        print("    No immediate actions needed.")

    print(f"\n{'='*60}\n")
    return report


def _suggest_actions(report: dict) -> list[str]:
    """Analyze report and suggest next steps."""
    actions = []

    # Check if GitHub repo exists
    gh = report.get("github", {})
    if "note" in gh:
        actions.append("Create GitHub repo at github.com/gobeyondfj-cmd/cryptoagent-ai and push code")

    # Check for issues needing response
    issues = report.get("github_issues", [])
    unanswered = [i for i in issues if i["comments"] == 0 and not i["is_pr"]]
    if unanswered:
        actions.append(f"Respond to {len(unanswered)} unanswered issue(s)")

    bug_issues = [i for i in issues if "bug" in [l.lower() for l in i["labels"]]]
    if bug_issues:
        bug_nums = ", ".join(f"#{i['number']}" for i in bug_issues)
        actions.append(f"Fix {len(bug_issues)} bug(s): {bug_nums}")

    feature_issues = [i for i in issues if any(l.lower() in ("enhancement", "feature") for l in i["labels"])]
    if feature_issues:
        actions.append(f"Review {len(feature_issues)} feature request(s)")

    # Download growth suggestions
    dl = report.get("downloads", {})
    recent = dl.get("recent", {})
    if isinstance(recent, dict) and recent.get("last_week", 0) < 100:
        actions.append("Consider promoting: post on Twitter/X, Reddit r/python, Hacker News")

    if not actions:
        actions.append("Package is healthy — keep monitoring for feedback")

    return actions


def main():
    parser = argparse.ArgumentParser(description="CryptoAgent AI package monitor")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--watch", type=int, metavar="SECONDS", help="Re-check every N seconds")
    args = parser.parse_args()

    if args.watch:
        print(f"Monitoring every {args.watch}s (Ctrl+C to stop)...")
        try:
            while True:
                print_report(as_json=args.json)
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\nStopped.")
    else:
        print_report(as_json=args.json)


if __name__ == "__main__":
    main()
