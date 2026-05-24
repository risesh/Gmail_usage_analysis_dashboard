"""
fetch_gmail_data.py
-------------------
Authenticates with Gmail via OAuth2 and fetches inbox threads.
Outputs a JSON file consumed by the dashboard.

Usage:
    python fetch_gmail_data.py --days 30 --output ../dashboard/data.json
"""

import os
import json
import argparse
from datetime import datetime, timedelta
from collections import defaultdict

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",   # needed for spam-marking
]

TOKEN_FILE  = "token.json"
CREDS_FILE  = "credentials.json"   # downloaded from Google Cloud Console


# ── Auth ──────────────────────────────────────────────────────────────────────

def get_gmail_service():
    """Return an authenticated Gmail API service object."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return build("gmail", "v1", credentials=creds)


# ── Fetching ──────────────────────────────────────────────────────────────────

def fetch_threads(service, days: int = 30, max_results: int = 500) -> list[dict]:
    """
    Fetch inbox threads newer than `days` days.
    Returns a list of thread summary dicts.
    """
    cutoff = (datetime.utcnow() - timedelta(days=days)).strftime("%Y/%m/%d")
    query  = f"in:inbox newer_than:{days}d"

    threads, page_token = [], None
    while True:
        params = dict(userId="me", q=query, maxResults=min(max_results, 50))
        if page_token:
            params["pageToken"] = page_token

        resp        = service.users().threads().list(**params).execute()
        batch       = resp.get("threads", [])
        threads    += batch
        page_token  = resp.get("nextPageToken")

        if not page_token or len(threads) >= max_results:
            break

    return threads[:max_results]


def enrich_thread(service, thread_id: str) -> dict:
    """Fetch full thread metadata (subject, sender, labels, date)."""
    raw = service.users().threads().get(
        userId="me", id=thread_id, format="metadata",
        metadataHeaders=["From", "Subject", "Date"]
    ).execute()

    messages = raw.get("messages", [])
    first    = messages[0] if messages else {}
    headers  = {h["name"]: h["value"] for h in first.get("payload", {}).get("headers", [])}
    labels   = first.get("labelIds", [])

    return {
        "thread_id": thread_id,
        "subject":   headers.get("Subject", "(no subject)"),
        "sender":    headers.get("From", ""),
        "date":      headers.get("Date", ""),
        "labels":    labels,
        "unread":    "UNREAD" in labels,
        "message_count": len(messages),
    }


# ── Analysis ──────────────────────────────────────────────────────────────────

def extract_domain(sender: str) -> str:
    """Extract domain from a From: header like 'Name <user@domain.com>'."""
    import re
    match = re.search(r"[\w.+-]+@([\w.-]+)", sender)
    return match.group(1).lower() if match else "unknown"


def categorise(domain: str) -> str:
    """Map a domain to a human-readable category."""
    mapping = {
        "magicbricks.com":        "Real estate spam",
        "neuraldsp.com":          "Guitar / music promo",
        "soundguitarlessons.com": "Guitar / music promo",
        "nicksingh.com":          "Career / tech newsletter",
        "datalemur.com":          "Career / tech newsletter",
        "getquickride.com":       "Transport / ride services",
        "accounts.google.com":    "Platform security alerts",
        "youtube.com":            "Platform security alerts",
        "kaggle.com":             "Platform onboarding",
    }
    for key, cat in mapping.items():
        if domain.endswith(key):
            return cat
    return "Other"


def analyse(threads: list[dict]) -> dict:
    """Produce category counts, sender stats, and unread ratios."""
    sender_counts  = defaultdict(int)
    category_counts = defaultdict(int)
    unread_by_sender = defaultdict(int)

    for t in threads:
        domain   = extract_domain(t["sender"])
        category = categorise(domain)
        sender_counts[domain]        += 1
        category_counts[category]    += 1
        if t["unread"]:
            unread_by_sender[domain] += 1

    total = len(threads)
    return {
        "total_threads":   total,
        "unread_threads":  sum(1 for t in threads if t["unread"]),
        "category_counts": dict(category_counts),
        "sender_counts":   dict(sender_counts),
        "unread_by_sender": dict(unread_by_sender),
        "generated_at":    datetime.utcnow().isoformat() + "Z",
    }


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Fetch and analyse Gmail inbox data.")
    parser.add_argument("--days",   type=int, default=30,                  help="Look-back window in days")
    parser.add_argument("--output", default="../dashboard/data/data.json", help="Output JSON path")
    parser.add_argument("--enrich", action="store_true",                   help="Fetch full metadata per thread (slower)")
    args = parser.parse_args()

    print(f"[1/3] Authenticating with Gmail...")
    service = get_gmail_service()

    print(f"[2/3] Fetching threads (last {args.days} days)...")
    threads = fetch_threads(service, days=args.days)
    print(f"      Found {len(threads)} threads.")

    if args.enrich:
        print(f"[2b ] Enriching {len(threads)} threads with full metadata...")
        threads = [enrich_thread(service, t["id"]) for t in threads]

    print(f"[3/3] Analysing and writing to {args.output}...")
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    result = {
        "threads": threads if args.enrich else [],
        "analysis": analyse(threads) if args.enrich else {},
        "raw_thread_ids": [t["id"] for t in threads],
    }
    with open(args.output, "w") as f:
        json.dump(result, f, indent=2)

    print("Done.")


if __name__ == "__main__":
    main()
