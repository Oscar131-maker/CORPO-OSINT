#!/usr/bin/env python3
"""
osint_dorks.py — Google Dorks OSINT via SerperDev + fast HTTP scraper.

Inputs : nombre, apellido, empresa, cargo, pais, dominio
Outputs: <nombre>_<apellido>_persona_<ts>.txt   (Grupo 1)
         <empresa>_empresa_<ts>.txt             (Grupo 2)

Scraping strategy (fast, no Playwright):
    1. httpx GET with realistic browser headers (TLS + HTTP/2)
    2. Trafilatura extracts Markdown from raw HTML
    3. Skips blocked domains (social media, known 403 sites)
    4. Deduplicates URLs across the entire session

Requirements:
    pip install httpx python-dotenv trafilatura
    Set SERPER_API_KEY in .env

Usage:
    python osint_dorks.py --nombre Daniela --apellido "Luque Diaz" \\
        --empresa TechCorp --cargo CEO --pais Nicaragua --dominio techcorp.com

    python osint_dorks.py --nombre Daniela --apellido "Luque Diaz" \\
        --empresa TechCorp --cargo CEO --pais Colombia --dominio techcorp.com \\
        --results 5 --output ./osint_output --skip-scrape
"""

import argparse
import asyncio
import io
import logging
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from utils.cost_tracker import get_tracker

import httpx
import trafilatura

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Optional parsers for static files (graceful fallback)
try:
    from pdfminer.high_level import extract_text as pdf_extract_text
    HAS_PDF = True
except ImportError:
    HAS_PDF = False

try:
    import openpyxl
    HAS_XLSX = True
except ImportError:
    HAS_XLSX = False

try:
    import docx as python_docx
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

SERPER_URL           = "https://google.serper.dev/search"
DEFAULT_RESULTS      = 10      # SERP results per dork
DEFAULT_SCRAPE_SEM   = 10      # concurrent HTTP scraping tasks
SEARCH_CONCURRENCY   = 5       # concurrent SerperDev API calls
SEARCH_MAX_RETRIES   = 3       # retries on 429 rate-limit
SEARCH_RETRY_DELAY   = 2.0     # base delay (seconds) for retry backoff
DEFAULT_OUTPUT_DIR   = Path(".")
SCRAPE_TIMEOUT       = 8.0     # seconds per URL
MAX_STATIC_BYTES     = 3_000_000   # 3 MB cap for PDFs/docs — skip if larger
MAX_PDF_TEXT_CHARS   = 80_000      # truncate PDF text after extraction

_GL_MAP = {
    "nicaragua": "ni", "colombia": "co", "mexico": "mx", "españa": "es",
    "argentina": "ar", "chile": "cl", "peru": "pe", "venezuela": "ve",
    "ecuador": "ec", "costa rica": "cr", "panama": "pa", "honduras": "hn",
    "guatemala": "gt", "el salvador": "sv", "estados unidos": "us",
    "united states": "us", "spain": "es",
}

# ─────────────────────────────────────────────────────────────────────────────
# DOMAIN BLACKLIST  (social media + known blockers → always 403 / JS-only)
# ─────────────────────────────────────────────────────────────────────────────

SKIP_DOMAINS: Set[str] = {
    # Social media
    "instagram.com", "www.instagram.com",
    "facebook.com", "www.facebook.com", "m.facebook.com", "fb.com",
    "linkedin.com", "www.linkedin.com",
    "twitter.com", "www.twitter.com", "x.com", "www.x.com",
    "youtube.com", "www.youtube.com", "youtu.be",
    "vimeo.com", "www.vimeo.com",
    "tiktok.com", "www.tiktok.com",
    "pinterest.com", "www.pinterest.com",
    "reddit.com", "www.reddit.com",
    "threads.net", "www.threads.net",
    # Known blockers
    "rocketreach.co", "www.rocketreach.co",
    "zoominfo.com", "www.zoominfo.com",
    "signalhire.com", "www.signalhire.com",
    "lusha.com", "www.lusha.com",
    "apollo.io", "www.apollo.io",
    # Observed 403 or consistently irrelevant in results_[n] logs
    "crunchbase.com", "www.crunchbase.com",
    "clutch.co", "www.clutch.co",
    "yelp.com", "www.yelp.com", "m.yelp.com",
    "fundacionareces.es", "www.fundacionareces.es",
    "academia.edu",
    "avvo.com", "www.avvo.com",
    "justia.com", "www.justia.com",
    "trellis.law", "www.trellis.law",
    "lbbonline.com", "www.lbbonline.com",
    "spacesmag.com", "www.spacesmag.com",
    "patrickgalvin.com", "www.patrickgalvin.com",
    "vamtam.com", "www.vamtam.com",
    "billboard.com", "www.billboard.com",
    "amazon.com", "www.amazon.com",
    "medium.com", "www.medium.com",
    "slideshare.net", "www.slideshare.net",
    "apple.com", "www.apple.com", "podcasts.apple.com",
    "sched.com", "www.sched.com",
    "reasonwhy.es", "www.reasonwhy.es",
    "extradigital.es", "www.extradigital.es",
    "diariodelpuerto.com", "www.diariodelpuerto.com",
    "qns.com", "www.qns.com",
    "ted.com", "www.ted.com",
    "browzwear.com", "www.browzwear.com",
    "balletacademyeast.com", "www.balletacademyeast.com",
    "circulocreativo.org", "www.circulocreativo.org",
    "palkerlaw.com", "www.palkerlaw.com",
    "gonzalezfirm.com", "www.gonzalezfirm.com",
    "apps.pancanal.com",
    "ventana-sur.com", "www.ventana-sur.com",
    "coosociety.com", "www.coosociety.com",
    "unrg.ac.id", "www.unrg.ac.id",
    "adscientificindex.com", "www.adscientificindex.com",
    "tfmoran.com", "www.tfmoran.com",
    "blogs.uco.edu", "www.blogs.uco.edu",
    "avantbakery.com", "www.avantbakery.com",
}

# ─────────────────────────────────────────────────────────────────────────────
# BROWSER-LIKE HEADERS (critical for avoiding 403)
# ─────────────────────────────────────────────────────────────────────────────

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "max-age=0",
}

# ─────────────────────────────────────────────────────────────────────────────
# QUERY CACHE (same-process deduplication)
# ─────────────────────────────────────────────────────────────────────────────

_QUERY_CACHE: Dict[str, List[Dict]] = {}


def clear_query_cache() -> None:
    """Reset the in-memory Serper query cache. Useful for unit tests."""
    _QUERY_CACHE.clear()


# ─────────────────────────────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────────────────────────────

log = logging.getLogger("osint_dorks")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)-8s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


# ─────────────────────────────────────────────────────────────────────────────
# DORK TEMPLATES  —  (category, query_template)
# Placeholders: {NOMBRE} {APELLIDO} {EMPRESA} {CARGO} {CIUDAD} {PAIS} {DOMINIO}
# ─────────────────────────────────────────────────────────────────────────────

PERSONA_DORKS: List[Tuple[str, str]] = [
    # ── BÚSQUEDA BASE ANCLADA ────────────────────────────────────────────────
    # The base anchored query is the highest-yield dork. Title and role variants
    # are removed because they consistently return zero or duplicate results
    # across results_[n] runs.
    ("BÚSQUEDA BASE ANCLADA", '"{NOMBRE} {APELLIDO}" "{EMPRESA}"'),
    ("BÚSQUEDA BASE ANCLADA", 'intitle:"{NOMBRE} {APELLIDO}" "{EMPRESA}"'),
    # ── BIO Y PERFIL PROFESIONAL ─────────────────────────────────────────────
    # One high-yield variant covers bio/about pages. The CV/profile/cargo
    # variants were largely duplicates of the base query.
    ("BIO Y PERFIL PROFESIONAL", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" bio OR "acerca de" OR "about" OR "sobre mí"'),
    # ── ENTREVISTAS Y APARICIONES ────────────────────────────────────────────
    # Three complementary dorks cover podcasts, conferences, and generic
    # interviews. TEDx/summit variants were very low-yield.
    ("ENTREVISTAS Y APARICIONES", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" entrevista OR interview OR podcast'),
    ("ENTREVISTAS Y APARICIONES", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" ponente OR speaker OR keynote OR conferencia'),
    ("ENTREVISTAS Y APARICIONES", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" congreso OR foro OR cumbre OR summit'),
    # ── CITAS Y DECLARACIONES EN MEDIOS ──────────────────────────────────────
    # Single quote/search dork. The press-release variant duplicated NOTICIAS.
    ("CITAS Y DECLARACIONES EN MEDIOS", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" "declaró" OR "dijo" OR "afirmó" OR "según"'),
    # ── ARTÍCULOS Y NOTICIAS ─────────────────────────────────────────────────
    ("ARTÍCULOS Y NOTICIAS", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" (inurl:blog OR inurl:post OR inurl:news OR inurl:nota)'),
    ("ARTÍCULOS Y NOTICIAS", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" after:2023-01-01'),
    # ── OPINIONES, INTERESES Y PERSONALIDAD ──────────────────────────────────
    # Two high-yield opinion/award dorks. The rest returned mostly zero results.
    ("OPINIONES, INTERESES Y PERSONALIDAD", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" "creo que" OR "opino que" OR "en mi opinión"'),
    ("OPINIONES, INTERESES Y PERSONALIDAD", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" premio OR award OR reconocimiento OR ganador'),
    # ── AUTORÍA EN MEDIOS ────────────────────────────────────────────────────
    # One inurl variant. The intext variant consistently returned zero results.
    ("AUTORÍA EN MEDIOS", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" inurl:author OR inurl:autor'),
    # ── ACTIVIDAD EMPRESARIAL Y REGISTROS LEGALES ────────────────────────────
    # Two dorks cover founder/executive status. Legal/registro variants were
    # almost always empty or irrelevant for a sales/LinkedIn report.
    ("ACTIVIDAD EMPRESARIAL Y REGISTROS LEGALES", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" fundador OR cofundador OR "co-founder" OR founder'),
    ("ACTIVIDAD EMPRESARIAL Y REGISTROS LEGALES", '"{NOMBRE} {APELLIDO}" "{EMPRESA}" directivo OR ejecutivo OR C-level OR board'),
]

EMPRESA_DORKS: List[Tuple[str, str]] = [
    # ── PERFIL GENERAL DE LA EMPRESA ─────────────────────────────────────────
    # Three focused dorks: founding/about narrative and the domain itself.
    # The inurl variants were redundant with the domain query and produced
    # mostly internal pages already known from the company website.
    ("PERFIL GENERAL DE LA EMPRESA", '"{EMPRESA}" "fundada en" OR "founded in" OR "año de fundación" OR historia'),
    ("PERFIL GENERAL DE LA EMPRESA", '"{EMPRESA}" "quiénes somos" OR "acerca de" OR "about us" OR misión OR visión'),
    ("PERFIL GENERAL DE LA EMPRESA", "site:{DOMINIO}"),
    # ── DIRECTORIOS Y RESEÑAS ────────────────────────────────────────────────
    # Removed entirely. Crunchbase/Trustpilot consistently return 403 or
    # generic snippets that do not improve the final report.
    # ── CLIENTES Y CASOS DE USO ──────────────────────────────────────────────
    # Two focused dorks. The case-study and partnership variants were mostly
    # duplicates of the clients/customers query.
    ("CLIENTES Y CASOS DE USO", '"{EMPRESA}" cliente OR customer OR "trabaja con" OR "works with"'),
    ("CLIENTES Y CASOS DE USO", '"{EMPRESA}" testimonio OR testimonial OR reseña OR review'),
    # ── COMPETENCIA Y POSICIONAMIENTO ────────────────────────────────────────
    # One dork. The related:{DOMINIO} operator is unreliable in Serper and
    # often returns zero results.
    ("COMPETENCIA Y POSICIONAMIENTO", '"{EMPRESA}" vs OR "versus" OR "comparado con" OR competitor OR competidor OR alternativa'),
    # ── NOTICIAS Y PRENSA RECIENTE ───────────────────────────────────────────
    # Two focused dorks. The scandal/lawsuit variant and press-release dork
    # returned zero results for the test profiles and are not essential for
    # a sales/LinkedIn report.
    ("NOTICIAS Y PRENSA RECIENTE", '"{EMPRESA}" (lanzamiento OR launch OR "nuevo producto" OR "nueva versión") after:2023-01-01'),
    ("NOTICIAS Y PRENSA RECIENTE", '"{EMPRESA}" "press release" OR comunicado OR "nota de prensa"'),
    # Note: DOCUMENTOS SENSIBLES Y EXPUESTOS removed entirely. It consistently
    # returned zero results in tests and consumed 11 paid queries per profile.
]

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _fill(template: str, v: Dict[str, str]) -> str:
    """Fill dork template with user variables."""
    try:
        return template.format_map(v)
    except KeyError as e:
        log.warning(f"Missing template variable: {e}")
        return template


def _safe(text: str, maxlen: int = 50) -> str:
    """Filesystem-safe slug."""
    return re.sub(r"[^\w\-]", "_", text.strip())[:maxlen].strip("_").lower()


def _is_blocked(url: str) -> bool:
    """Check if URL belongs to a blacklisted domain."""
    try:
        host = urlparse(url).netloc.lower()
        # Check exact match and parent domain (e.g. 'es.linkedin.com')
        if host in SKIP_DOMAINS:
            return True
        parts = host.split(".")
        if len(parts) >= 2:
            parent = ".".join(parts[-2:])
            if parent in SKIP_DOMAINS:
                return True
    except Exception:
        pass
    return False


async def serper_search(
    query: str,
    api_key: str,
    gl: str,
    hl: str,
    num: int,
    http_client: httpx.AsyncClient,
) -> List[Dict]:
    """Call SerperDev and return organic results list with retry on 429.

    Duplicate queries in the same process are cached and not billed again.
    """
    cached = _QUERY_CACHE.get(query)
    if cached is not None:
        log.info(f"  [CACHE] {query[:60]}")
        return cached

    get_tracker().add_serper_query(phase="Phase 5", query=query)
    for attempt in range(1, SEARCH_MAX_RETRIES + 1):
        try:
            resp = await http_client.post(
                SERPER_URL,
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json={"q": query, "gl": gl, "hl": hl, "num": num},
            )
            resp.raise_for_status()
            results = resp.json().get("organic", [])
            _QUERY_CACHE[query] = results
            return results
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429 and attempt < SEARCH_MAX_RETRIES:
                delay = SEARCH_RETRY_DELAY * attempt
                await asyncio.sleep(delay)
                continue
            if exc.response.status_code == 400:
                # Bad query syntax, no point retrying
                _QUERY_CACHE[query] = []
                return []
            log.warning(f"  SerperDev error for [{query[:60]}]: {exc}")
            _QUERY_CACHE[query] = []
            return []
        except Exception as exc:
            log.warning(f"  SerperDev error for [{query[:60]}]: {exc}")
            _QUERY_CACHE[query] = []
            return []
    _QUERY_CACHE[query] = []
    return []


# File extensions that should be parsed as static (not HTML)
_STATIC_EXT = {
    ".pdf", ".xlsx", ".xls", ".docx", ".doc", ".pptx", ".ppt",
    ".csv", ".json", ".xml", ".sql", ".log", ".txt", ".md",
}

_TEXT_EXT = {".csv", ".json", ".xml", ".sql", ".log", ".txt", ".md"}


def _get_extension(url: str) -> str:
    """Extract lowercase file extension from URL path."""
    path = urlparse(url).path.lower()
    for ext in _STATIC_EXT:
        if path.endswith(ext):
            return ext
    return ""


def _parse_static(content: bytes, ext: str, url: str) -> str:
    """Parse binary/text static file into plain text / markdown."""

    # ── PDF ───────────────────────────────────────────────────────────────
    if ext == ".pdf":
        if not HAS_PDF:
            return "[PDF no parseable: instala pdfminer.six]"
        try:
            text = pdf_extract_text(io.BytesIO(content)).strip()
            if len(text) > MAX_PDF_TEXT_CHARS:
                text = text[:MAX_PDF_TEXT_CHARS] + "\n\n[... PDF truncado ...]"
            return text
        except Exception as e:
            return f"[PDF error: {e}]"

    # ── XLSX / XLS ────────────────────────────────────────────────────────
    if ext in (".xlsx", ".xls"):
        if not HAS_XLSX:
            return "[XLSX no parseable: instala openpyxl]"
        try:
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            lines = []
            for sheet in wb.sheetnames:
                ws = wb[sheet]
                lines.append(f"## Hoja: {sheet}")
                for row in ws.iter_rows(values_only=True):
                    cells = [str(c) if c is not None else "" for c in row]
                    lines.append(" | ".join(cells))
                lines.append("")
            wb.close()
            return "\n".join(lines).strip()
        except Exception as e:
            return f"[XLSX error: {e}]"

    # ── DOCX ──────────────────────────────────────────────────────────────
    if ext in (".docx", ".doc"):
        if not HAS_DOCX:
            return "[DOCX no parseable: instala python-docx]"
        try:
            doc = python_docx.Document(io.BytesIO(content))
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            return "\n\n".join(paragraphs).strip()
        except Exception as e:
            return f"[DOCX error: {e}]"

    # ── PPTX ──────────────────────────────────────────────────────────────
    if ext in (".pptx", ".ppt"):
        try:
            from pptx import Presentation
            prs = Presentation(io.BytesIO(content))
            texts = []
            for slide in prs.slides:
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        texts.append(shape.text_frame.text)
            return "\n\n".join(t for t in texts if t.strip()).strip()
        except ImportError:
            return "[PPTX no parseable: instala python-pptx]"
        except Exception as e:
            return f"[PPTX error: {e}]"

    # ── Plain text files (CSV, JSON, SQL, LOG, TXT, XML, MD) ─────────────
    if ext in _TEXT_EXT:
        try:
            text = content.decode("utf-8", errors="replace")
            # Truncate extremely long files (>50KB text)
            if len(text) > 50_000:
                text = text[:50_000] + "\n\n[... truncado a 50KB ...]"
            return text.strip()
        except Exception as e:
            return f"[TEXT error: {e}]"

    return ""


# ─────────────────────────────────────────────────────────────────────────────
# CONTENT CLEANING — Filters noise from scraped pages
# ─────────────────────────────────────────────────────────────────────────────

def _is_xml_feed(text: str) -> bool:
    """Detect XML/RSS/Atom feeds and other structural non-content."""
    stripped = text.strip()[:500]
    if stripped.startswith("<?xml") or stripped.startswith("<rss") or stripped.startswith("<feed"):
        return True
    if "<channel>" in stripped and "<item>" in stripped:
        return True
    return False


def _build_keywords(vars_: Dict[str, str]) -> List[str]:
    """Build relevance keywords from dork variables (longest first)."""
    kw = []
    nombre = vars_.get("NOMBRE", "").strip()
    apellido = vars_.get("APELLIDO", "").strip()
    empresa = vars_.get("EMPRESA", "").strip()
    dominio = vars_.get("DOMINIO", "").strip()
    if nombre and apellido:
        kw.append(f"{nombre} {apellido}")
    if empresa:
        kw.append(empresa)
    if dominio:
        kw.append(dominio)
    if apellido:
        kw.append(apellido)
    if nombre:
        kw.append(nombre)
    return kw


def _count_mentions(text: str, keywords: List[str]) -> int:
    """Count total keyword mentions (case-insensitive)."""
    text_lower = text.lower()
    return sum(text_lower.count(kw.lower()) for kw in keywords if kw)


def _extract_relevant_paragraphs(
    text: str,
    keywords: List[str],
    context: int = 2,
) -> str:
    """
    Extract only paragraphs containing keyword matches plus N context
    paragraphs before and after each match. Preserves order, deduplicates.
    """
    paragraphs = text.split("\n\n")
    if len(paragraphs) <= 6:
        return text  # Short text, keep everything

    matched_indices = set()
    kw_lower = [kw.lower() for kw in keywords if kw]

    for i, para in enumerate(paragraphs):
        para_lower = para.lower()
        if any(kw in para_lower for kw in kw_lower):
            for j in range(max(0, i - context), min(len(paragraphs), i + context + 1)):
                matched_indices.add(j)

    if not matched_indices:
        return text[:2000] + "\n\n[... contenido sin menciones directas del objetivo ...]" if len(text) > 2000 else text

    selected = []
    sorted_idx = sorted(matched_indices)
    prev = -2
    for idx in sorted_idx:
        if idx > prev + 1:
            selected.append("[...]")
        selected.append(paragraphs[idx])
        prev = idx

    return "\n\n".join(selected)


def clean_scraped_content(
    text: str,
    vars_: Dict[str, str],
    url: str,
    min_mentions: int = 2,
    min_words_for_check: int = 150,
) -> str:
    """
    Apply all cleaning filters to scraped text:
      1. Reject XML/RSS feeds
      2. Check relevance density (min mentions of target keywords)
      3. Extract only relevant paragraphs with context window
    Returns cleaned text or empty string if content is irrelevant.
    """
    if not text or not text.strip():
        return ""

    # Filter 1: XML/RSS/Atom feeds
    if _is_xml_feed(text):
        log.info(f"    [CLEAN] XML/RSS feed descartado: {url[:60]}")
        return ""

    keywords = _build_keywords(vars_)
    word_count = len(text.split())

    # Filter 2: Relevance density
    if word_count > min_words_for_check:
        mentions = _count_mentions(text, keywords)
        if mentions < min_mentions:
            log.info(f"    [CLEAN] Baja relevancia ({mentions} menciones en {word_count} palabras): {url[:60]}")
            return ""

    # Filter 3: Context window extraction (only for long texts)
    if word_count > 300:
        text = _extract_relevant_paragraphs(text, keywords)

    return text.strip()


async def fast_extract(
    url: str,
    semaphore: asyncio.Semaphore,
    http_client: httpx.AsyncClient,
) -> str:
    """
    Fast text extraction:
      - Static files (PDF, XLSX, DOCX, CSV, etc.) → dedicated parsers
      - HTML pages → httpx GET + Trafilatura → Markdown
    No browser required. Handles 403 gracefully.
    """
    async with semaphore:
        try:
            ext = _get_extension(url)

            if ext and ext in _STATIC_EXT:
                # HEAD check: skip files larger than MAX_STATIC_BYTES
                try:
                    head = await http_client.head(url, follow_redirects=True)
                    content_length = int(head.headers.get("content-length", 0))
                    if content_length > MAX_STATIC_BYTES:
                        log.info(f"    [SKIP] Archivo demasiado grande ({content_length/1_000_000:.1f}MB): {url[:60]}")
                        return ""
                except Exception:
                    pass  # HEAD not supported — proceed with GET anyway

                # Binary-safe download for static files
                resp = await http_client.get(url, follow_redirects=True)
                if resp.status_code == 200:
                    if len(resp.content) > MAX_STATIC_BYTES:
                        log.info(f"    [SKIP] Contenido descargado demasiado grande ({len(resp.content)/1_000_000:.1f}MB): {url[:60]}")
                        return ""
                    return _parse_static(resp.content, ext, url)
                else:
                    log.info(f"    [{resp.status_code}] {url[:70]}")
                    return ""

            # Default: HTML page
            resp = await http_client.get(url, follow_redirects=True)
            if resp.status_code == 200:
                md = trafilatura.extract(
                    resp.text,
                    include_links=True,
                    include_formatting=True,
                    include_tables=True,
                    favor_recall=True,
                    url=url,
                )
                return md or ""
            else:
                log.info(f"    [{resp.status_code}] {url[:70]}")
                return ""
        except httpx.TimeoutException:
            log.info(f"    [TIMEOUT] {url[:70]}")
            return ""
        except Exception as exc:
            log.info(f"    [ERROR] {url[:50]}: {type(exc).__name__}")
            return ""


def _write_entry(
    fh,
    category: str,
    dork: str,
    title: str,
    url: str,
    text: str,
) -> None:
    """Write one result block to the open file handle."""
    fh.write(f"## Categoría: {category}\n")
    fh.write(f"> Dork: {dork}\n\n")
    fh.write(f"Título: {title}\n")
    fh.write(f"URL: {url}\n")
    fh.write("Texto:\n")
    fh.write((text.strip() if text.strip() else "[Sin contenido extraíble]") + "\n")
    fh.write("------------------------\n\n")
    fh.flush()


# ─────────────────────────────────────────────────────────────────────────────
# CORE — PROCESS ONE GROUP
# ─────────────────────────────────────────────────────────────────────────────

async def process_group(
    dorks: List[Tuple[str, str]],
    vars_: Dict[str, str],
    group_label: str,
    api_key: str,
    output_path: Path,
    gl: str,
    hl: str,
    num: int,
    skip_scrape: bool,
    scrape_sem: asyncio.Semaphore,
    http_client: httpx.AsyncClient,
    scraped_urls: Set[str],
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    total_dorks = len(dorks)
    skipped_dup = 0
    skipped_blocked = 0
    scraped_count = 0
    log.info(f"\n{'═'*52}")
    log.info(f"  Grupo: {group_label}  ({total_dorks} dorks)")
    log.info(f"  Archivo: {output_path}")
    log.info(f"{'═'*52}")

    # ── Phase A: Parallel search ──────────────────────────────────────────────
    search_sem = asyncio.Semaphore(SEARCH_CONCURRENCY)
    t0 = time.perf_counter()

    async def _do_search(idx: int, category: str, template: str):
        dork_query = _fill(template, vars_)
        async with search_sem:
            results = await serper_search(dork_query, api_key, gl, hl, num, http_client)
        return idx, category, dork_query, results

    search_tasks = [
        _do_search(i, cat, tpl)
        for i, (cat, tpl) in enumerate(dorks, 1)
    ]
    all_searches = await asyncio.gather(*search_tasks)
    all_searches = sorted(all_searches, key=lambda x: x[0])
    search_time = time.perf_counter() - t0
    log.info(f"  {total_dorks} búsquedas completadas en {search_time:.1f}s")

    # ── Phase B: Deduplicate, filter, collect URLs ────────────────────────────
    # Each URL maps to its first occurrence info
    url_meta: Dict[str, Tuple[str, str, str, str]] = {}  # url → (category, dork, title, snippet)
    ordered_urls: List[str] = []

    for idx, category, dork_query, results in all_searches:
        if not results:
            log.info(f"[{idx:02d}/{total_dorks}] {category} → 0 resultados")
            continue
        new_urls = 0
        blocked = 0
        dups = 0
        for result in results:
            url = result.get("link", "")
            title = result.get("title", "Sin título")
            snippet = result.get("snippet", "")
            if not url:
                continue
            if url in scraped_urls:
                dups += 1
                skipped_dup += 1
                continue
            scraped_urls.add(url)
            if _is_blocked(url):
                blocked += 1
                skipped_blocked += 1
                continue
            if url not in url_meta:
                url_meta[url] = (category, dork_query, title, snippet)
                ordered_urls.append(url)
                new_urls += 1
        parts = [f"{len(results)} res"]
        if new_urls:
            parts.append(f"{new_urls} nuevas")
        if blocked:
            parts.append(f"{blocked} bloq")
        if dups:
            parts.append(f"{dups} dup")
        log.info(f"[{idx:02d}/{total_dorks}] {category} → {', '.join(parts)}")

    log.info(f"  {len(ordered_urls)} URLs únicas para scrapear")

    # ── Phase C: Parallel scraping ────────────────────────────────────────────
    scraped_texts: Dict[str, str] = {}

    if skip_scrape:
        for url in ordered_urls:
            _, _, _, snippet = url_meta[url]
            scraped_texts[url] = snippet or "[Scraping omitido con --skip-scrape]"
        scraped_count = len(ordered_urls)
    elif ordered_urls:
        t0 = time.perf_counter()

        async def _do_scrape(url: str) -> Tuple[str, str]:
            raw = await fast_extract(url, scrape_sem, http_client)
            cleaned = clean_scraped_content(raw, vars_, url) if raw else ""
            return url, cleaned

        scrape_tasks = [_do_scrape(u) for u in ordered_urls]
        scrape_results = await asyncio.gather(*scrape_tasks)
        for url, text in scrape_results:
            scraped_texts[url] = text
        scraped_count = len(ordered_urls)
        scrape_time = time.perf_counter() - t0
        kept = sum(1 for t in scraped_texts.values() if t.strip())
        log.info(f"  Scraping completado en {scrape_time:.1f}s ({kept} con contenido, {scraped_count - kept} filtradas)")

    # ── Phase D: Write file in original dork order ────────────────────────────
    with output_path.open("w", encoding="utf-8") as fh:
        fh.write(f"# OSINT Report — {group_label}\n")
        fh.write(f"# Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        fh.write(f"# Variables: {vars_}\n")
        fh.write("\n" + "="*60 + "\n\n")

        written_urls: Set[str] = set()
        for _idx, category, dork_query, results in all_searches:
            if not results:
                continue
            for result in results:
                url = result.get("link", "")
                title = result.get("title", "Sin título")
                if not url or url in written_urls:
                    continue
                text = scraped_texts.get(url, "")
                if not text.strip():
                    continue
                _write_entry(fh, category, dork_query, title, url, text)
                written_urls.add(url)

    log.info(
        f"✓ {group_label} guardado → {output_path}  │  "
        f"scraped={scraped_count}  dup_skip={skipped_dup}  blocked_skip={skipped_blocked}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

async def run(
    vars_: Dict[str, str],
    api_key: str,
    output_dir: Path,
    gl: str,
    hl: str,
    num: int,
    skip_scrape: bool,
    scrape_concurrency: int,
    timestamp: str,
) -> None:
    scrape_sem = asyncio.Semaphore(scrape_concurrency)
    safe_nombre  = _safe(f"{vars_['NOMBRE']}_{vars_['APELLIDO']}")
    safe_empresa = _safe(vars_["EMPRESA"])

    # Global URL deduplication across both groups
    scraped_urls: Set[str] = set()

    async with httpx.AsyncClient(
        headers=BROWSER_HEADERS,
        timeout=httpx.Timeout(SCRAPE_TIMEOUT, connect=8.0),
        follow_redirects=True,
        http2=True,
        verify=False,
    ) as http_client:

        t0 = time.perf_counter()

        await process_group(
            dorks=PERSONA_DORKS,
            vars_=vars_,
            group_label="PERSONA",
            api_key=api_key,
            output_path=output_dir / f"{safe_nombre}_persona_{timestamp}.txt",
            gl=gl, hl=hl, num=num,
            skip_scrape=skip_scrape,
            scrape_sem=scrape_sem,
            http_client=http_client,
            scraped_urls=scraped_urls,
        )

        await process_group(
            dorks=EMPRESA_DORKS,
            vars_=vars_,
            group_label="EMPRESA",
            api_key=api_key,
            output_path=output_dir / f"{safe_empresa}_empresa_{timestamp}.txt",
            gl=gl, hl=hl, num=num,
            skip_scrape=skip_scrape,
            scrape_sem=scrape_sem,
            http_client=http_client,
            scraped_urls=scraped_urls,
        )

        elapsed = time.perf_counter() - t0
        log.info(f"\nTotal: {len(scraped_urls)} URLs únicas procesadas en {elapsed:.1f}s")


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    setup_logging()

    parser = argparse.ArgumentParser(
        description="Google Dorks OSINT — SerperDev + fast HTTP scraper.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            '  python osint_dorks.py --nombre Daniela --apellido "Luque Diaz" \\\n'
            "      --empresa TechCorp --cargo CEO --pais Nicaragua --dominio techcorp.com\n\n"
            '  python osint_dorks.py --nombre Ana --apellido Garcia \\\n'
            "      --empresa Acme --cargo Directora --pais Colombia --dominio acme.co \\\n"
            "      --results 3 --skip-scrape --output ./osint_output\n\n"
            "Set SERPER_API_KEY in .env"
        ),
    )
    parser.add_argument("--nombre",   required=True, help="Nombre de la persona.")
    parser.add_argument("--apellido", required=True, help="Apellido(s) de la persona.")
    parser.add_argument("--empresa",  required=True, help="Nombre de la empresa.")
    parser.add_argument("--cargo",    required=True, help="Cargo / posición.")
    parser.add_argument("--ciudad",   required=True, help="Ciudad donde opera la persona/empresa.")
    parser.add_argument("--pais",     required=True, help="País (para geo-targeting de búsqueda).")
    parser.add_argument("--dominio",  required=True, help="Dominio de la empresa (sin https://).")
    parser.add_argument("--results",  type=int, default=DEFAULT_RESULTS, metavar="N",
                        help=f"Resultados SERP por dork (default: {DEFAULT_RESULTS}).")
    parser.add_argument("--gl",       default=None, metavar="CODE",
                        help="Código de país Google (ej. us, es, co). Inferido de --pais si no se indica.")
    parser.add_argument("--hl",       default="es", metavar="LANG",
                        help="Idioma de interfaz Google (default: es).")
    parser.add_argument("--output",   default=str(DEFAULT_OUTPUT_DIR), metavar="DIR",
                        help="Directorio de salida (default: directorio actual).")
    parser.add_argument("--skip-scrape", action="store_true",
                        help="Omitir scraping; guardar solo snippet de SERP.")
    parser.add_argument("--scrape-concurrency", type=int, default=DEFAULT_SCRAPE_SEM, metavar="N",
                        help=f"Peticiones HTTP concurrentes (default: {DEFAULT_SCRAPE_SEM}).")
    args = parser.parse_args()

    api_key = os.environ.get("SERPER_API_KEY", "")
    if not api_key:
        log.error("SERPER_API_KEY no está definido. Agrégalo al archivo .env.")
        sys.exit(1)

    gl = args.gl or _GL_MAP.get(args.pais.lower().strip(), "us")
    log.info(f"País: {args.pais} → gl={gl}, hl={args.hl}")

    vars_ = {
        "NOMBRE":   args.nombre,
        "APELLIDO": args.apellido,
        "EMPRESA":  args.empresa,
        "CARGO":    args.cargo,
        "CIUDAD":   args.ciudad,
        "PAIS":     args.pais,
        "DOMINIO":  re.sub(r"^https?://", "", args.dominio).rstrip("/"),
    }

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log.info(f"Timestamp del lote: {timestamp}")
    log.info(f"Variables: {vars_}")

    asyncio.run(run(
        vars_=vars_,
        api_key=api_key,
        output_dir=Path(args.output),
        gl=gl,
        hl=args.hl,
        num=args.results,
        skip_scrape=args.skip_scrape,
        scrape_concurrency=args.scrape_concurrency,
        timestamp=timestamp,
    ))

    log.info("Extracción completa.")


if __name__ == "__main__":
    main()
