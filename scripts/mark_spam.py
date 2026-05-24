"""
mark_spam.py
------------
Marks all threads from specified senders as SPAM, removing them from the inbox.
Reads from the thread data produced by fetch_gmail_data.py.

Usage:
    # Mark a specific sender's threads as spam
    python mark_spam.py --sender magicbricks.com

    # Mark multiple senders
    python mark_spam.py --sender magicbricks.com neuraldsp.com soundguitarlessons.com

    # Dry run (print thread IDs without actually marking)
    python mark_spam.py --sender magicbricks.com --dry-run

    # Mark threads from a file of thread IDs (one per line)
    python mark_spam.py --thread-file thread_ids.txt
"""

import argparse
import json
import os
import time
from fetch_gmail_data import get_gmail_service, extract_domain


def load_thread_ids(data_path: str, domains: list[str]) -> list[str]:
    """Load thread IDs from the data JSON and filter by sender domain."""
    with open(data_path) as f:
        data = json.load(f)

    thread_ids = []
    for thread in data.get("threads", []):
        domain = extract_domain(thread.get("sender", ""))
        if any(domain.endswith(d) for d in domains):
            thread_ids.append(thread["thread_id"])
    return thread_ids


def mark_threads_as_spam(service, thread_ids: list[str], dry_run: bool = False, delay: float = 0.1):
    """
    Move threads to SPAM and remove from INBOX.
    Includes rate-limiting delay between calls.
    """
    total   = len(thread_ids)
    success = 0
    failed  = []

    print(f"{'[DRY RUN] ' if dry_run else ''}Processing {total} threads...")

    for i, thread_id in enumerate(thread_ids, 1):
        if dry_run:
            print(f"  [{i}/{total}] Would mark {thread_id} as spam")
            success += 1
            continue

        try:
            service.users().threads().modify(
                userId="me",
                id=thread_id,
                body={
                    "addLabelIds":    ["SPAM"],
                    "removeLabelIds": ["INBOX", "UNREAD"],
                }
            ).execute()
            print(f"  [{i}/{total}] ✓ {thread_id}")
            success += 1
            time.sleep(delay)   # avoid hitting Gmail API rate limits

        except Exception as e:
            print(f"  [{i}/{total}] ✗ {thread_id} — {e}")
            failed.append(thread_id)

    print(f"\nDone. {success}/{total} threads processed.")
    if failed:
        print(f"Failed IDs: {failed}")

    return success, failed


def main():
    parser = argparse.ArgumentParser(description="Mark sender threads as spam in Gmail.")
    parser.add_argument("--sender",      nargs="+", default=[],    help="Sender domains to block (e.g. magicbricks.com)")
    parser.add_argument("--thread-file", default=None,             help="Path to file with one thread ID per line")
    parser.add_argument("--data",        default="../dashboard/data/data.json", help="Path to enriched data JSON")
    parser.add_argument("--dry-run",     action="store_true",      help="Print actions without executing them")
    parser.add_argument("--delay",       type=float, default=0.1,  help="Delay (seconds) between API calls")
    args = parser.parse_args()

    if not args.sender and not args.thread_file:
        parser.error("Provide at least one --sender domain or --thread-file.")

    print("[1/2] Authenticating with Gmail...")
    service = get_gmail_service()

    thread_ids = []

    if args.thread_file:
        with open(args.thread_file) as f:
            thread_ids += [line.strip() for line in f if line.strip()]
        print(f"      Loaded {len(thread_ids)} thread IDs from {args.thread_file}.")

    if args.sender and os.path.exists(args.data):
        domain_threads = load_thread_ids(args.data, args.sender)
        print(f"      Loaded {len(domain_threads)} threads matching senders {args.sender}.")
        thread_ids += domain_threads

    if not thread_ids:
        # Fall back to live search if no data file
        print("[2/2] No data file found — searching Gmail live...")
        for domain in args.sender:
            query  = f"in:inbox from:@{domain}"
            resp   = service.users().threads().list(userId="me", q=query, maxResults=500).execute()
            ids    = [t["id"] for t in resp.get("threads", [])]
            thread_ids += ids
            print(f"      Found {len(ids)} threads from {domain}.")

    thread_ids = list(dict.fromkeys(thread_ids))   # deduplicate, preserve order
    print(f"[2/2] Marking {len(thread_ids)} threads as spam...")
    mark_threads_as_spam(service, thread_ids, dry_run=args.dry_run, delay=args.delay)


if __name__ == "__main__":
    main()
