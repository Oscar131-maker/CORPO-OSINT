#!/usr/bin/env python3
"""
company_profiler.py — Agentic company intelligence profiler.

Phases:
    1  → URL normalisation + SSL fallback (https → http)
    2  → Heuristic link discovery from homepage (identity + offer scoring)
    3  → Content extraction via scraper_text.extract_text_async
    4  → Sales profile synthesis with Gemini (streaming)
    5  → Save {domain}_ventas.txt

Usage:
    python company_profiler.py empresa.com
    python company_profiler.py https://empresa.com --output ./perfiles
    python company_profiler.py empresa.com --no-thinking

Requirements:
    pip install google-genai httpx lxml
    Set env var: GEMINI_API_KEY=<your_key>
"""

import argparse
import asyncio
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from lxml import html as lhtml

from scraper_text import extract_text_async, fetch_html_async, extract_from_html, normalise_markdown

from config import GEMINI_MODEL_PROFILER
from utils.gemini_client import gemini_call_sync, load_prompt

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

MAX_CONTEXT_CHARS = 50_000
MIN_CONTEXT_CHARS = 100
MAX_IDENTITY_URLS = 2
MAX_OFFER_URLS = 2
HTTP_TIMEOUT = 20.0
DEFAULT_OUTPUT_DIR = Path(".")

IDENTITY_KEYWORDS = {
    "acerca", "about", "nosotros", "empresa", "who-we-are", "who_we_are",
    "historia", "company", "about-us", "quienes-somos", "quienessomos",
    "equipo", "team", "mision", "vision", "fundacion", "our-story",
}
OFFER_KEYWORDS = {
    "servicios", "services", "productos", "products", "soluciones",
    "solutions", "portafolio", "portfolio", "oferta", "catalogo",
    "catalog", "offerings", "what-we-do", "what_we_do",
}


# ─────────────────────────────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────────────────────────────

log: logging.Logger = logging.getLogger("company_profiler")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)-8s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 1 — URL NORMALISATION + SSL FALLBACK
# ─────────────────────────────────────────────────────────────────────────────

async def normalise_url(raw: str) -> Optional[str]:
    """
    1. Strip whitespace + trailing slashes.
    2. Add https:// if missing.
    3. Try HTTPS; on SSL / connection failure fall back to HTTP.
    4. Follow redirects and return the final settled URL.
    """
    raw = raw.strip().rstrip("/")
    if "://" not in raw:
        raw = "https://" + raw

    candidates = [raw]
    if raw.startswith("https://"):
        candidates.append("http://" + raw[8:])

    for url in candidates:
        scheme = urlparse(url).scheme
        try:
            async with httpx.AsyncClient(
                follow_redirects=True,
                timeout=HTTP_TIMEOUT,
                verify=(scheme == "https"),
            ) as client:
                resp = await client.get(url)
                final = str(resp.url).rstrip("/")
                log.info(f"Phase 1: normalised → {final}")
                return final
        except httpx.ConnectError as exc:
            log.warning(f"Phase 1: {url} → ConnectError ({exc}), trying fallback.")
        except Exception as exc:
            log.warning(f"Phase 1: {url} → {type(exc).__name__}: {exc}, trying fallback.")

    log.error(f"Phase 1: could not reach {raw} with https or http.")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 2 — HEURISTIC LINK DISCOVERY (SCORING)
# ─────────────────────────────────────────────────────────────────────────────

def _same_domain(netloc_a: str, netloc_b: str) -> bool:
    """Compare domains ignoring www. prefix."""
    return netloc_a.lstrip("www.") == netloc_b.lstrip("www.")


def _score_links(
    base_url: str,
    page_html: str,
) -> Tuple[List[str], List[str]]:
    """
    Phase 2: Parse all <a href> anchors, convert to absolute URLs,
    discard external/mailto/tel/# links, then classify by keyword groups.
    Handles SPA hash routes (/#/about) by extracting the fragment path.
    """
    base_parsed = urlparse(base_url)
    base_netloc = base_parsed.netloc

    try:
        tree = lhtml.fromstring(page_html, base_url=base_url)
    except Exception as exc:
        log.warning(f"Phase 2: lxml parse error: {exc}")
        return [], []

    identity: List[str] = []
    offer: List[str] = []
    seen = set()

    for a in tree.xpath("//a[@href]"):
        href = (a.get("href") or "").strip()
        anchor = (a.text_content() or "").strip().lower()

        if not href:
            continue
        if href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        if href.startswith("#") and "/" not in href:
            continue

        # SPA hash route: /#/servicios  →  treat fragment as path
        if href.startswith("/#/"):
            href = href[2:]

        abs_url = urljoin(base_url, href)
        parsed = urlparse(abs_url)

        # Skip external links
        if parsed.netloc and not _same_domain(base_netloc, parsed.netloc):
            continue

        # Normalise: strip query+fragment for dedup (keep path only)
        clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
        if clean == base_url.rstrip("/") or clean in seen:
            continue
        seen.add(clean)

        check = (href + " " + anchor).lower()
        if len(identity) < MAX_IDENTITY_URLS and any(kw in check for kw in IDENTITY_KEYWORDS):
            identity.append(abs_url)
        elif len(offer) < MAX_OFFER_URLS and any(kw in check for kw in OFFER_KEYWORDS):
            offer.append(abs_url)

    log.info(f"Phase 2: found {len(identity)} identity URL(s): {identity}")
    log.info(f"Phase 2: found {len(offer)} offer URL(s): {offer}")
    return identity, offer


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 3 — CONTENT EXTRACTION
# ─────────────────────────────────────────────────────────────────────────────

def _html_to_text(html: str, url: str) -> str:
    """Run Trafilatura extraction + normalisation on already-fetched HTML."""
    md = extract_from_html(html, url)
    return normalise_markdown(md) if md else ""


async def extract_subpage_context(urls: List[str]) -> List[str]:
    """Phase 3: Extract text from sub-pages (identity/offer) sequentially."""
    parts: List[str] = []
    for url in urls:
        log.info(f"Phase 3: extracting sub-page → {url}")
        try:
            text = await extract_text_async(url)
            if text.strip():
                parts.append(f"<!-- SOURCE: {url} -->\n{text}")
            else:
                log.warning(f"Phase 3: empty result for {url}")
        except Exception as exc:
            log.warning(f"Phase 3: extraction failed for {url}: {exc}")
    return parts


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 4 — GEMINI SYNTHESIS (STREAMING)
# ─────────────────────────────────────────────────────────────────────────────

def generate_profile(
    domain: str,
    context: str,
    api_key: str,
    use_thinking: bool = True,
    model: str = GEMINI_MODEL_PROFILER,
) -> str:
    """
    Phase 4: Build prompt from /prompts file, call Gemini, return full profile string.
    """
    prompt_template = load_prompt("phase_4_company_intelligence.txt")

    warning = ""
    if len(context) < MIN_CONTEXT_CHARS:
        warning = (
            "ATENCIÓN: El contenido extraído es muy escaso o nulo. "
            "Deduce lo que puedas del nombre de dominio, pero indica "
            "explícitamente que la web carece de información indexable.\n\n"
        )

    prompt = prompt_template.format(
        warning=warning,
        domain=domain,
        context=context or "(sin contenido)",
    )

    log.info(f"Phase 4: calling Gemini ({model}, thinking=MINIMAL) …")
    print("\n" + "─" * 52)
    print(f"  PERFIL: {domain}")
    print("─" * 52)

    try:
        full_response = gemini_call_sync(
            prompt=prompt,
            api_key=api_key,
            model=model,
            thinking_level="MINIMAL",
            phase_label="Phase 4",
        )
        print(full_response)
        print("─" * 52)
    except Exception as exc:
        log.error(f"Phase 4: Gemini error: {exc}")
        full_response = f"[Error al generar perfil: {exc}]"

    return full_response


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 5 — SAVE
# ─────────────────────────────────────────────────────────────────────────────

def save_profile(profile: str, domain: str, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w\-]", "_", domain)
    path = output_dir / f"{safe}_ventas.txt"
    path.write_text(profile, encoding="utf-8")
    log.info(f"Phase 5: profile saved → {path}")
    return path


# ─────────────────────────────────────────────────────────────────────────────
# ORCHESTRATION
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ProfilerResult:
    base_url: str
    domain: str
    context: str
    identity_urls: List[str] = field(default_factory=list)
    offer_urls: List[str] = field(default_factory=list)


async def run_discovery(target: str) -> Optional[ProfilerResult]:
    """
    Phases 1–3: normalise URL, discover links, extract content.
    Homepage is stealth-fetched ONCE; its HTML is reused for both link scoring
    (Phase 2) and text extraction (Phase 3) to avoid a redundant browser session.
    """

    # Phase 1
    base_url = await normalise_url(target)
    if not base_url:
        return None
    domain = urlparse(base_url).netloc

    # Phase 2+3 homepage: single stealth fetch reused for both scoring and extraction
    log.info(f"Phase 2+3: stealth-fetching homepage → {base_url}")
    home_html = await fetch_html_async(base_url)

    identity_urls: List[str] = []
    offer_urls: List[str] = []
    parts: List[str] = []

    if home_html:
        identity_urls, offer_urls = _score_links(base_url, home_html)
        home_text = _html_to_text(home_html, base_url)
        if home_text:
            parts.append(f"<!-- SOURCE: {base_url} -->\n{home_text}")
        else:
            log.warning("Phase 3: Trafilatura extracted empty text from homepage.")
    else:
        log.warning("Phase 2+3: stealth fetch failed for homepage; no links or home text.")

    # Phase 3 — sub-pages (identity + offer)
    sub_urls = identity_urls + offer_urls
    if sub_urls:
        log.info(f"Phase 3: extracting {len(sub_urls)} sub-page(s): {sub_urls}")
        parts += await extract_subpage_context(sub_urls)

    context = "\n\n---\n\n".join(parts)
    context = re.sub(r"\n{4,}", "\n\n\n", context)[:MAX_CONTEXT_CHARS]
    log.info(f"Phase 3: total context = {len(context):,} chars")

    return ProfilerResult(
        base_url=base_url,
        domain=domain,
        context=context,
        identity_urls=identity_urls,
        offer_urls=offer_urls,
    )


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    setup_logging()

    parser = argparse.ArgumentParser(
        description="Agentic company intelligence profiler using Gemini.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python company_profiler.py empresa.com\n"
            "  python company_profiler.py https://empresa.com --output ./perfiles\n"
            "  python company_profiler.py empresa.com --no-thinking\n\n"
            "Set GEMINI_API_KEY as environment variable."
        ),
    )
    parser.add_argument("target", help="Domain or URL of the company to profile.")
    parser.add_argument("--output", metavar="DIR", default=str(DEFAULT_OUTPUT_DIR),
                        help="Directory to save the profile (default: current dir).")
    parser.add_argument("--no-thinking", action="store_true",
                        help="Disable Gemini thinking mode (faster, less thorough).")
    parser.add_argument("--model", default=GEMINI_MODEL_PROFILER,
                        help=f"Gemini model name (default: {GEMINI_MODEL_PROFILER}).")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        log.error("GEMINI_API_KEY environment variable is not set.")
        sys.exit(1)

    result = asyncio.run(run_discovery(args.target))
    if result is None:
        log.error("Discovery failed. Aborting.")
        sys.exit(1)

    profile = generate_profile(
        domain=result.domain,
        context=result.context,
        api_key=api_key,
        use_thinking=not args.no_thinking,
        model=args.model,
    )

    save_profile(profile, result.domain, Path(args.output))


if __name__ == "__main__":
    main()
