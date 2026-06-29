"""
phase2_mapping.py — Map LinkedIn profile data to structured fields.
"""

import json
from typing import Any, Dict, List

from utils.logger import OrchestrationLogger


def map_profile(
    profile_items: List[Dict],
    logger: OrchestrationLogger,
) -> Dict[str, Any]:
    """
    Map LinkedIn profile raw data to structured fields.

    Takes the first experience entry as the most recent/current position.

    Returns:
        Dictionary with: fullname, first_name, last_name, headline,
        public_identifier, profile_picture_url, about, location,
        company, title, description, experience, education,
        projects, certifications, languages.
    """
    log = logger.log

    if not profile_items:
        log.error("No profile data available.")
        return {}

    item = profile_items[0]
    basic = item.get("basic_info", {})

    # Extract from first experience entry (most recent position)
    experiences = item.get("experience", [])
    current_exp = experiences[0] if experiences else {}

    mapped = {
        "fullname": basic.get("fullname", ""),
        "first_name": basic.get("first_name", ""),
        "last_name": basic.get("last_name", ""),
        "headline": basic.get("headline", ""),
        "public_identifier": basic.get("public_identifier", ""),
        "profile_picture_url": basic.get("profile_picture_url", ""),
        "about": basic.get("about", ""),
        "location": basic.get("location", {}),
        "company": current_exp.get("company", basic.get("current_company", "")),
        "title": current_exp.get("title", ""),
        "description": current_exp.get("description", ""),
        "experience": experiences,
        "education": item.get("education", []),
        "projects": item.get("projects", []),
        "certifications": item.get("certifications", []),
        "languages": item.get("languages", []),
    }

    log.info(f"Mapped profile: {mapped['fullname']} | {mapped['title']} @ {mapped['company']}")
    log.debug(f"Full mapped data: {json.dumps(mapped, ensure_ascii=False, indent=2)}")

    return mapped
