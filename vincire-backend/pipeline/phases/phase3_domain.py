"""
phase3_domain.py — Company domain discovery & verification via Gemini AI.
"""

import re
from typing import Any, Dict

import httpx

from config import GEMINI_MODEL_DOMAIN
from utils.gemini_client import gemini_call, load_prompt
from utils.logger import OrchestrationLogger


async def discover_domain(
    profile_data: Dict[str, Any],
    gemini_key: str,
    logger: OrchestrationLogger,
) -> str:
    """
    Use Gemini AI to find the company's main corporate domain based on profile data.

    Steps:
        1. Build context from company name, title, description, location
        2. Ask Gemini (gemini-3.1-flash-lite + url_context) to deduce the corporate domain
        3. Verify reachability via HTTPS

    Returns:
        Domain string (e.g. "empresa.com")
    """
    log = logger.log

    company = profile_data.get("company", "")
    title = profile_data.get("title", "")
    description = profile_data.get("description", "")
    location = profile_data.get("location", {})
    country = location.get("country", "") if isinstance(location, dict) else ""

    prompt_template = load_prompt("phase_3_domain_discovery.txt")
    prompt = prompt_template.format(
        company=company,
        title=title,
        description=description,
        country=country,
    )

    log.info(f"Asking Gemini ({GEMINI_MODEL_DOMAIN}) to find domain for: {company}")

    raw = await gemini_call(
        prompt=prompt,
        api_key=gemini_key,
        model=GEMINI_MODEL_DOMAIN,
        thinking_level="MINIMAL",
        use_url_context=True,
        phase_label="Phase 3",
    )

    # Clean up: remove any protocol, www, trailing slashes, extra text
    domain = re.sub(r"^https?://", "", raw.strip())
    domain = re.sub(r"^www\.", "", domain)
    domain = domain.strip().rstrip("/").split()[0]  # Take first word only

    log.info(f"Gemini discovered domain: {domain}")

    # Verification step: check if the domain is reachable
    log.info(f"Verifying domain reachability: {domain}")
    try:
        async with httpx.AsyncClient(
            follow_redirects=True, timeout=15.0, verify=False
        ) as client:
            resp = await client.get(f"https://{domain}")
            if resp.status_code < 400:
                log.info(f"Domain verified ✓ (HTTP {resp.status_code})")
            else:
                log.warning(f"Domain returned HTTP {resp.status_code} — proceeding anyway")
    except Exception as exc:
        log.warning(f"Domain verification failed: {exc} — proceeding anyway")

    return domain
