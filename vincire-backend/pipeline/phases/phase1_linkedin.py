"""
phase1_linkedin.py — LinkedIn profile, posts, and comments extraction via Apify.
"""

import json
from pathlib import Path
from typing import Dict, List, Tuple

from apify_client import ApifyClient

from linkedin_info import (
    ACTOR_PROFILE, ACTOR_POSTS, ACTOR_COMMENTS,
    _run_actor, _parse_username, _extract_fullname, _safe_name,
)
from utils.logger import OrchestrationLogger


def extract_linkedin(
    linkedin_url: str,
    apify_token: str,
    output_dir: Path,
    timestamp: str,
    posts_limit: int,
    comments_limit: int,
    logger: OrchestrationLogger,
) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    """
    Extract LinkedIn profile details, posts, and comments.

    Returns:
        Tuple of (profile_items, posts_items, comments_items)
    """
    log = logger.log

    username = _parse_username(linkedin_url)
    log.info(f"Username extracted: {username}")

    client = ApifyClient(apify_token)

    # Profile — pass both profileUrls AND username to override Apify saved defaults
    log.info("Extracting profile...")
    profile_items = _run_actor(client, ACTOR_PROFILE, {
        "profileUrls": [f"https://www.linkedin.com/in/{username}/"],
        "username": username,
    })
    log.info(f"Profile items received: {len(profile_items)}")

    # Posts
    log.info(f"Extracting posts (limit={posts_limit})...")
    posts_items = _run_actor(client, ACTOR_POSTS, {
        "usernames": [username],
        "maxResults": posts_limit,
    })
    log.info(f"Posts received: {len(posts_items)}")

    # Comments
    log.info(f"Extracting comments (limit={comments_limit})...")
    comments_items = _run_actor(client, ACTOR_COMMENTS, {
        "usernames": [username],
        "maxResults": comments_limit,
    })
    log.info(f"Comments received: {len(comments_items)}")

    # Save raw JSON files
    fullname = _extract_fullname(profile_items, username)
    safe_fullname = _safe_name(fullname)

    for data, suffix in [
        (profile_items, "detalles"),
        (posts_items, "posts"),
        (comments_items, "comentarios"),
    ]:
        path = output_dir / f"{safe_fullname}_{suffix}_{timestamp}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        log.info(f"Saved: {path}")

    return profile_items, posts_items, comments_items
