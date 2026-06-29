#!/usr/bin/env python3
"""
linkedin_info.py — LinkedIn data extractor via Apify actors.

Actors used:
    Profile    VhxlqQXRwhW8H5hNV
    Posts      r4oNX7IHlW4RQAjKP
    Comments   7TNcROe1C2CQDO3wl

Usage:
    python linkedin_info.py johndoe janedoe
    python linkedin_info.py --usernames-file usernames.txt
    python linkedin_info.py johndoe --posts-limit 50 --comments-limit 50 --output ./results

Requirements:
    pip install apify-client
    Set env var: APIFY_TOKEN=apify_api_<your_token>
"""

import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from apify_client import ApifyClient

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not installed; rely on shell environment

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

ACTOR_PROFILE  = "VhxlqQXRwhW8H5hNV"
ACTOR_POSTS    = "r4oNX7IHlW4RQAjKP"
ACTOR_COMMENTS = "7TNcROe1C2CQDO3wl"

DEFAULT_POSTS_LIMIT    = 100
DEFAULT_COMMENTS_LIMIT = 100
DEFAULT_OUTPUT_DIR     = Path(".")

# ─────────────────────────────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────────────────────────────

log: logging.Logger = logging.getLogger("linkedin_info")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)-8s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

_LI_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/in/([^/?#\s]+)", re.I
)


def _parse_username(raw: str) -> str:
    """
    Accept either a full LinkedIn URL or a plain username slug.
    https://www.linkedin.com/in/oscar-munoz-123/  →  oscar-munoz-123
    oscar-munoz-123                               →  oscar-munoz-123
    """
    m = _LI_URL_RE.search(raw.strip())
    return m.group(1).rstrip("/") if m else raw.strip()


def _safe_name(raw: str) -> str:
    """Convert a display name or username to a filesystem-safe snake_case string."""
    cleaned = re.sub(r"[^\w\s\-]", "", raw.strip()).strip()
    cleaned = re.sub(r"[\s\-]+", "_", cleaned)
    return cleaned.lower()[:60] or "unknown"


def _run_actor(client: ApifyClient, actor_id: str, run_input: Dict[str, Any]) -> List[Dict]:
    """Call an Apify actor synchronously and return all dataset items."""
    log.info(f"  → Running actor {actor_id} …")
    run = client.actor(actor_id).call(run_input=run_input)
    if run is None:
        log.error(f"  Actor {actor_id} returned no run object.")
        return []
    items = list(client.dataset(run["defaultDatasetId"]).iterate_items())
    log.info(f"  ← {len(items)} item(s) received.")
    return items


def _save_json(data: List[Dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info(f"  ✓ Saved → {path}  ({path.stat().st_size / 1024:.1f} KB)")


def _extract_fullname(profile_items: List[Dict], username: str) -> str:
    """Extract full name from profile results; fall back to username."""
    if not profile_items:
        return username
    item = profile_items[0]
    # Actor VhxlqQXRwhW8H5hNV nests data under basic_info
    basic = item.get("basic_info") or {}
    full  = (basic.get("fullname") or basic.get("fullName") or "").strip()
    first = (basic.get("first_name") or basic.get("firstName") or "").strip()
    last  = (basic.get("last_name")  or basic.get("lastName")  or "").strip()
    # Fallback: some actors return fields at root level
    if not full and not first:
        full  = (item.get("fullName") or "").strip()
        first = (item.get("firstName") or "").strip()
        last  = (item.get("lastName")  or "").strip()
    name = full or f"{first} {last}".strip() or username
    return name


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 3-5 — PER-USERNAME EXTRACTION
# ─────────────────────────────────────────────────────────────────────────────

def process_username(
    username: str,
    client: ApifyClient,
    timestamp: str,
    output_dir: Path,
    posts_limit: int,
    comments_limit: int,
) -> None:
    log.info(f"{'─' * 52}")
    log.info(f"Processing: {username}")

    # ── Phase 3: Profile ────────────────────────────────────────────────────
    log.info("Phase 3: extracting profile …")
    profile_items = _run_actor(client, ACTOR_PROFILE, {
        "profileUrls": [f"https://www.linkedin.com/in/{username}/"],
    })

    fullname     = _extract_fullname(profile_items, username)
    safe_fullname = _safe_name(fullname)
    log.info(f"  Full name: {fullname!r}  →  safe: {safe_fullname!r}")

    _save_json(profile_items, output_dir / f"{safe_fullname}_detalles_{timestamp}.json")

    # ── Phase 4: Posts ──────────────────────────────────────────────────────
    log.info("Phase 4: extracting posts …")
    posts_items = _run_actor(client, ACTOR_POSTS, {
        "usernames":  [username],
        "maxResults": posts_limit,
    })
    _save_json(posts_items, output_dir / f"{safe_fullname}_post_{timestamp}.json")

    # ── Phase 5: Comments ───────────────────────────────────────────────────
    log.info("Phase 5: extracting comments …")
    comments_items = _run_actor(client, ACTOR_COMMENTS, {
        "usernames":  [username],
        "maxResults": comments_limit,
    })
    _save_json(comments_items, output_dir / f"{safe_fullname}_comentarios_{timestamp}.json")

    log.info(
        f"✓ {username} done — "
        f"profile: {len(profile_items)}, "
        f"posts: {len(posts_items)}, "
        f"comments: {len(comments_items)}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    setup_logging()

    parser = argparse.ArgumentParser(
        description="LinkedIn data extractor via Apify (profile + posts + comments).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python linkedin_info.py johndoe janedoe\n"
            "  python linkedin_info.py --usernames-file usernames.txt\n"
            "  python linkedin_info.py johndoe --posts-limit 50 --output ./results\n\n"
            "Set APIFY_TOKEN as environment variable."
        ),
    )
    parser.add_argument("usernames", nargs="*", metavar="USERNAME",
                        help="One or more LinkedIn usernames (slug from profile URL).")
    parser.add_argument("--usernames-file", metavar="FILE",
                        help="Text file with one username per line (# = comment).")
    parser.add_argument("--posts-limit", type=int, default=DEFAULT_POSTS_LIMIT,
                        help=f"Max posts to fetch per user (default: {DEFAULT_POSTS_LIMIT}).")
    parser.add_argument("--comments-limit", type=int, default=DEFAULT_COMMENTS_LIMIT,
                        help=f"Max comments to fetch per user (default: {DEFAULT_COMMENTS_LIMIT}).")
    parser.add_argument("--output", metavar="DIR", default=str(DEFAULT_OUTPUT_DIR),
                        help="Output directory for JSON files (default: current dir).")
    args = parser.parse_args()

    # ── Collect usernames ────────────────────────────────────────────────────
    usernames: List[str] = list(args.usernames)
    if args.usernames_file:
        fp = Path(args.usernames_file)
        if not fp.exists():
            parser.error(f"--usernames-file not found: {fp}")
        with fp.open(encoding="utf-8") as f:
            usernames.extend(
                line.strip() for line in f
                if line.strip() and not line.startswith("#")
            )

    if not usernames:
        parser.error("Provide at least one username via argument or --usernames-file.")

    # ── Auth ─────────────────────────────────────────────────────────────────
    token = os.environ.get("APIFY_TOKEN", "")
    if not token:
        log.error("APIFY_TOKEN environment variable is not set.")
        sys.exit(1)

    # ── Phase 1: shared timestamp for this entire batch ──────────────────────
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = Path(args.output)
    client = ApifyClient(token)

    log.info(f"Batch start | users: {len(usernames)} | timestamp: {timestamp}")

    # ── Phase 2: sequential master loop ─────────────────────────────────────
    for raw_input in usernames:
        username = _parse_username(raw_input)
        if username != raw_input:
            log.info(f"URL detected → username extracted: {username!r}")
        try:
            process_username(
                username=username,
                client=client,
                timestamp=timestamp,
                output_dir=output_dir,
                posts_limit=args.posts_limit,
                comments_limit=args.comments_limit,
            )
        except Exception as exc:
            log.error(f"[{username}] Unhandled error: {exc}")

    log.info("Batch complete.")


if __name__ == "__main__":
    main()
