"""
phase4_company.py — Company intelligence: profiler + sitemap + tech fingerprinting.
"""

import asyncio
import json
import traceback
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

import httpx

from company_profiler import run_discovery, generate_profile, save_profile
from sitemap_counter import discover_sitemaps, process_sitemap, build_report, print_report, save_report
from tech_spy import load_signatures, run as tech_spy_run, SIGNATURES_FILE
from osint_dorks import _safe

from utils.logger import OrchestrationLogger


async def run_company_intelligence(
    domain: str,
    output_dir: Path,
    gemini_key: str,
    logger: OrchestrationLogger,
) -> Dict[str, Any]:
    """
    Run all company intelligence tools on the given domain.

    Sub-phases:
        4A — Company Profiler (Gemini synthesis)
        4B — Sitemap Counter (URL breakdown)
        4C — Tech Spy (technology fingerprinting)

    Returns:
        Dictionary with keys: company_profile, sitemap_report, tech_spy
    """
    log = logger.log
    results: Dict[str, Any] = {}

    # ── 4A: Company Profiler ─────────────────────────────────────────────────
    log.info("Phase 4A: Running company_profiler...")
    try:
        discovery = await run_discovery(domain)
        if discovery:
            profile_text = generate_profile(
                domain=discovery.domain,
                context=discovery.context,
                api_key=gemini_key,
                use_thinking=True,
            )
            save_profile(profile_text, discovery.domain, output_dir)
            results["company_profile"] = profile_text
            log.info(f"Company profile generated ({len(profile_text)} chars)")
        else:
            results["company_profile"] = "[Error: Discovery failed for domain]"
            log.warning("Company profiler discovery failed")
    except Exception as exc:
        results["company_profile"] = f"[Error: {exc}]"
        log.error(f"Company profiler error: {exc}")
        log.debug(traceback.format_exc())

    # ── 4B: Sitemap Counter ──────────────────────────────────────────────────
    log.info("Phase 4B: Running sitemap_counter...")
    try:
        semaphore = asyncio.Semaphore(10)
        async with httpx.AsyncClient(
            follow_redirects=True, max_redirects=5,
            timeout=15.0,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"},
            verify=False,
        ) as client:
            sitemap_urls = await discover_sitemaps(client, domain)
            combined: Dict[str, int] = {}
            for surl in sitemap_urls:
                for cat, cnt in (await process_sitemap(surl, client, semaphore)).items():
                    combined[cat] = combined.get(cat, 0) + cnt

        netloc = urlparse(f"https://{domain}").netloc or domain
        report = build_report(netloc, combined)
        print_report(report)

        report_path = output_dir / f"sitemap_{_safe(domain)}.json"
        save_report(report, report_path)
        results["sitemap_report"] = report
        log.info(f"Sitemap: {report.get('total_urls', 0)} total URLs")
    except Exception as exc:
        results["sitemap_report"] = {"error": str(exc)}
        log.error(f"Sitemap counter error: {exc}")
        log.debug(traceback.format_exc())

    # ── 4C: Tech Spy ─────────────────────────────────────────────────────────
    log.info("Phase 4C: Running tech_spy...")
    try:
        compiled = load_signatures(SIGNATURES_FILE)
        url = f"https://{domain}"
        await tech_spy_run(
            urls=[url],
            compiled=compiled,
            concurrency=10,
            timeout=10,
            output_dir=output_dir,
            fmt="json",
        )
        # Read latest tech_spy JSON
        tech_files = sorted(output_dir.glob("tech_spy_*.json"), reverse=True)
        if tech_files:
            tech_data = json.loads(tech_files[0].read_text(encoding="utf-8"))
            results["tech_spy"] = tech_data
            techs = tech_data[0].get("technologies", []) if tech_data else []
            log.info(f"Technologies detected: {', '.join(techs) if techs else 'none'}")
        else:
            results["tech_spy"] = []
    except Exception as exc:
        results["tech_spy"] = [{"error": str(exc)}]
        log.error(f"Tech spy error: {exc}")
        log.debug(traceback.format_exc())

    return results
