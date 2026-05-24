"""
analyse_inbox.py
----------------
Runs a full analysis on your Gmail inbox and prints a summary report.
Can also write a dashboard-ready JSON file.

Usage:
    python analyse_inbox.py
    python analyse_inbox.py --days 60 --output report.json
"""

import argparse
import json
from collections import defaultdict
from fetch_gmail_data import get_gmail_service, fetch_threads, enrich_thread, analyse, extract_domain, categorise


NEVER_OPENED_HEURISTIC_DOMAINS = [
    # Add domains you suspect you never read
    "magicbricks.com",
    "getquickride.com",
    "soundguitarlessons.com",
    "neuraldsp.com",
]


def print_report(analysis: dict, threads: list[dict]):
    divider = "─" * 60
    print(f"\n{divider}")
    print("  Gmail Inbox Analysis Report")
    print(divider)
    print(f"  Generated:       {analysis['generated_at']}")
    print(f"  Total threads:   {analysis['total_threads']}")
    unread_pct = round(analysis['unread_threads'] / max(analysis['total_threads'], 1) * 100)
    print(f"  Unread:          {analysis['unread_threads']} ({unread_pct}%)")
    print()

    print("  Category breakdown:")
    for cat, count in sorted(analysis["category_counts"].items(), key=lambda x: -x[1]):
        pct = round(count / analysis["total_threads"] * 100)
        bar = "█" * (pct // 5)
        print(f"    {cat:<35} {count:>4} emails  {bar}")
    print()

    print("  Top senders (by volume):")
    for domain, count in sorted(analysis["sender_counts"].items(), key=lambda x: -x[1])[:10]:
        unread = analysis["unread_by_sender"].get(domain, 0)
        print(f"    {domain:<35} {count:>4} total  {unread:>4} unread")
    print()

    print("  Potential spam / never-opened senders:")
    for domain in NEVER_OPENED_HEURISTIC_DOMAINS:
        count  = analysis["sender_counts"].get(domain, 0)
        unread = analysis["unread_by_sender"].get(domain, 0)
        if count:
            pct_unread = round(unread / count * 100)
            print(f"    {domain:<35} {count:>4} threads  {pct_unread}% unread")
    print(divider)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days",   type=int, default=30)
    parser.add_argument("--output", default=None, help="Write JSON report to this path")
    args = parser.parse_args()

    print(f"Authenticating...")
    service = get_gmail_service()

    print(f"Fetching threads (last {args.days} days)...")
    raw_threads = fetch_threads(service, days=args.days)
    print(f"Enriching {len(raw_threads)} threads...")
    threads = [enrich_thread(service, t["id"]) for t in raw_threads]

    stats = analyse(threads)
    print_report(stats, threads)

    if args.output:
        with open(args.output, "w") as f:
            json.dump({"threads": threads, "analysis": stats}, f, indent=2)
        print(f"\nJSON report written to {args.output}")


if __name__ == "__main__":
    main()
