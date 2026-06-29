"""
phase5_dorks.py — OSINT Google Dorks execution for persona and empresa groups.
"""

import asyncio
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

from osint_dorks import (
    PERSONA_DORKS, EMPRESA_DORKS, process_group,
    _safe, _GL_MAP, BROWSER_HEADERS, SCRAPE_TIMEOUT, DEFAULT_SCRAPE_SEM,
)
from utils.logger import OrchestrationLogger


async def run_osint_dorks(
    profile_data: Dict[str, Any],
    domain: str,
    serper_key: str,
    output_dir: Path,
    timestamp: str,
    skip_scrape: bool,
    num_results: int,
    logger: OrchestrationLogger,
    empresa_source_path: Optional[Path] = None,
) -> Tuple[Path, Path]:
    """
    Run Google Dorks for both persona and empresa groups.

    If empresa_source_path is provided, empresa dorks are skipped and the cached
    file is copied to the output path. This avoids repeated Serper queries for
    the same company in bulk runs.

    Returns:
        Tuple of (persona_output_path, empresa_output_path)
    """
    log = logger.log

    location = profile_data.get("location", {})
    city = location.get("city", "") if isinstance(location, dict) else ""
    country = location.get("country", "") if isinstance(location, dict) else ""

    vars_ = {
        "NOMBRE": profile_data.get("first_name", ""),
        "APELLIDO": profile_data.get("last_name", ""),
        "EMPRESA": profile_data.get("company", ""),
        "CARGO": profile_data.get("title", ""),
        "CIUDAD": city,
        "PAIS": country,
        "DOMINIO": re.sub(r"^https?://", "", domain).rstrip("/"),
    }

    gl = _GL_MAP.get(country.lower().strip(), "us")
    hl = "es"

    log.info(f"OSINT Dork variables: {vars_}")
    log.info(f"Geo: gl={gl}, hl={hl}")

    safe_nombre = _safe(f"{vars_['NOMBRE']}_{vars_['APELLIDO']}")
    safe_empresa = _safe(vars_["EMPRESA"])

    persona_path = output_dir / f"{safe_nombre}_persona_{timestamp}.txt"
    empresa_path = output_dir / f"{safe_empresa}_empresa_{timestamp}.txt"

    scraped_urls = set()
    scrape_sem = asyncio.Semaphore(DEFAULT_SCRAPE_SEM)

    async with httpx.AsyncClient(
        headers=BROWSER_HEADERS,
        timeout=httpx.Timeout(SCRAPE_TIMEOUT, connect=8.0),
        follow_redirects=True,
        http2=True,
        verify=False,
    ) as http_client:

        # Persona dorks
        log.info(f"Running PERSONA dorks ({len(PERSONA_DORKS)} queries)...")
        await process_group(
            dorks=PERSONA_DORKS,
            vars_=vars_,
            group_label="PERSONA",
            api_key=serper_key,
            output_path=persona_path,
            gl=gl, hl=hl, num=num_results,
            skip_scrape=skip_scrape,
            scrape_sem=scrape_sem,
            http_client=http_client,
            scraped_urls=scraped_urls,
        )

        # Empresa dorks
        if empresa_source_path and empresa_source_path.exists():
            log.info(f"Using cached empresa OSINT → {empresa_source_path}")
            shutil.copy2(empresa_source_path, empresa_path)
        else:
            log.info(f"Running EMPRESA dorks ({len(EMPRESA_DORKS)} queries)...")
            await process_group(
                dorks=EMPRESA_DORKS,
                vars_=vars_,
                group_label="EMPRESA",
                api_key=serper_key,
                output_path=empresa_path,
                gl=gl, hl=hl, num=num_results,
                skip_scrape=skip_scrape,
                scrape_sem=scrape_sem,
                http_client=http_client,
                scraped_urls=scraped_urls,
            )

    log.info(f"Total unique URLs scraped: {len(scraped_urls)}")
    return persona_path, empresa_path
