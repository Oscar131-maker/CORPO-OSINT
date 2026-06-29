#!/usr/bin/env python3
"""
scraper_text.py — Async multi-format web scraper with anti-bot evasion.

Phases:
    1  → URL routing (HEAD request → html vs. static file)
    2  → Browser navigation with Playwright stealth + lazy-load scroll
    3A → Heuristic text extraction via Trafilatura (→ Markdown)
    3B → Static file parsers (PDF, XLSX, CSV, DOCX, XML, JSON, SQL, LOG)
    4  → Markdown normalisation (handled inside 3A/3B)
    5  → Save with domain+timestamp filename, 2 MB chunking, structured logs

Usage:
    python scraper_text.py <url> [<url> ...]
    python scraper_text.py --urls-file urls.txt
    python scraper_text.py https://example.com --output-dir ./results --max-browsers 3

Install:
    pip install playwright playwright-stealth trafilatura "pdfminer.six" openpyxl python-docx pandas aiohttp lxml
    playwright install chromium
"""

import asyncio
import aiohttp
import argparse
import io
import json
import logging
import random
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse

import openpyxl
import pandas as pd
import trafilatura
from docx import Document as DocxDocument
from pdfminer.high_level import extract_text as _pdf_extract
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
from playwright_stealth import Stealth
from trafilatura.settings import use_config as traf_use_config

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

DEFAULT_OUTPUT_DIR = Path("output")
DEFAULT_MAX_BROWSERS = 5
MAX_RETRIES = 3
BROWSER_HARD_TIMEOUT = 60          # seconds (asyncio-level kill switch)
PAGE_GOTO_TIMEOUT = 30_000         # ms (Playwright)
NETWORK_IDLE_TIMEOUT = 10_000      # ms (best-effort)
SCROLL_PAUSE_MIN = 0.5             # seconds
SCROLL_PAUSE_MAX = 1.5             # seconds
MAX_SCROLL_STABLE_ITERS = 3        # consecutive equal-height iters → stop
CHUNK_SIZE_BYTES = 2 * 1024 * 1024 # 2 MB
PDF_MIN_CHARS = 50                  # threshold for OCR warning

STATIC_EXTENSIONS = frozenset({
    ".pdf", ".xlsx", ".xls", ".csv", ".xml",
    ".docx", ".doc", ".json", ".sql", ".log",
})

STATIC_CONTENT_TYPES = frozenset({
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "text/csv",
    "application/xml",
    "text/xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/json",
    "application/sql",
})

USER_AGENTS: List[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36 Edg/121.0.0.0",
]

VIEWPORTS = [
    {"width": 1920, "height": 1080},
    {"width": 1440, "height": 900},
    {"width": 1366, "height": 768},
    {"width": 1280, "height": 800},
    {"width": 2560, "height": 1440},
]

# ─────────────────────────────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────────────────────────────

log: logging.Logger = logging.getLogger("scraper")


def setup_logging(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / f"scraper_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    fmt = "%(asctime)s [%(levelname)-8s] %(message)s"
    logging.basicConfig(
        level=logging.INFO,
        format=fmt,
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 1 — URL ROUTING
# ─────────────────────────────────────────────────────────────────────────────

def _url_ext(url: str) -> str:
    return Path(urlparse(url).path).suffix.lower()


async def route_url(session: aiohttp.ClientSession, url: str) -> str:
    """Return 'static' or 'html' by inspecting the URL extension then Content-Type."""
    if _url_ext(url) in STATIC_EXTENSIONS:
        return "static"
    try:
        async with session.head(
            url,
            allow_redirects=True,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            ct = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if any(st in ct for st in STATIC_CONTENT_TYPES):
                return "static"
    except Exception as exc:
        log.warning(f"[{url}] HEAD request failed ({exc}). Assuming HTML.")
    return "html"


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 2 — BROWSER NAVIGATION, EVASION & LAZY-LOAD SCROLL
# ─────────────────────────────────────────────────────────────────────────────

async def _scroll_page(page) -> None:
    """Scroll until page height stabilises (lazy-load detection)."""
    stable = 0
    prev_h = 0
    while stable < MAX_SCROLL_STABLE_ITERS:
        await page.evaluate("window.scrollBy(0, window.innerHeight * 0.9)")
        await asyncio.sleep(random.uniform(SCROLL_PAUSE_MIN, SCROLL_PAUSE_MAX))
        try:
            curr_h = await page.evaluate("document.body.scrollHeight")
        except Exception:
            break
        if curr_h == prev_h:
            stable += 1
        else:
            stable = 0
            prev_h = curr_h


async def _do_browser_scrape(url: str, pw, ua: str, vp: dict) -> Optional[str]:
    """Open one browser context, navigate, scroll, return raw HTML."""
    browser = await pw.chromium.launch(headless=True)
    context = await browser.new_context(
        user_agent=ua,
        viewport=vp,
        java_script_enabled=True,
        ignore_https_errors=True,
    )
    page = await context.new_page()
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=PAGE_GOTO_TIMEOUT)
        status = resp.status if resp else 0
        if status in (403, 503):
            log.warning(f"[{url}] HTTP {status} received.")
            return None
        await _scroll_page(page)
        try:
            await page.wait_for_load_state("networkidle", timeout=NETWORK_IDLE_TIMEOUT)
        except PlaywrightTimeout:
            pass
        return await page.content()
    except PlaywrightTimeout:
        log.warning(f"[{url}] Playwright page timeout.")
        return None
    finally:
        try:
            await page.close()
            await context.close()
            await browser.close()
        except Exception:
            pass


async def scrape_html(url: str, pw, semaphore: asyncio.Semaphore) -> Optional[str]:
    """Phase 2: Stealth-scrape with retry logic and hard asyncio timeout."""
    for attempt in range(1, MAX_RETRIES + 1):
        async with semaphore:
            ua = random.choice(USER_AGENTS)
            vp = random.choice(VIEWPORTS)
            try:
                html = await asyncio.wait_for(
                    _do_browser_scrape(url, pw, ua, vp),
                    timeout=BROWSER_HARD_TIMEOUT,
                )
                if html:
                    return html
            except asyncio.TimeoutError:
                log.warning(f"[{url}] Hard timeout on attempt {attempt}/{MAX_RETRIES}.")
            except Exception as exc:
                log.warning(f"[{url}] Browser error on attempt {attempt}/{MAX_RETRIES}: {exc}")

            if attempt < MAX_RETRIES:
                backoff = random.uniform(3, 8)
                log.info(f"[{url}] Retrying in {backoff:.1f}s …")
                await asyncio.sleep(backoff)

    log.error(f"[{url}] All {MAX_RETRIES} browser attempts failed. Skipping.")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 3A — HEURISTIC TEXT EXTRACTION (HTML → Markdown)
# ─────────────────────────────────────────────────────────────────────────────

def extract_from_html(html: str, url: str) -> Optional[str]:
    """Phase 3A: Trafilatura heuristic extraction; no static CSS selectors."""
    cfg = traf_use_config()
    cfg.set("DEFAULT", "EXTRACTION_TIMEOUT", "30")

    md = trafilatura.extract(
        html,
        url=url,
        output_format="markdown",
        include_tables=True,
        include_links=True,
        include_images=False,
        favor_precision=True,
        config=cfg,
    )
    if not md or not md.strip():
        log.warning(f"[{url}] Precision pass empty — retrying with recall mode.")
        md = trafilatura.extract(
            html,
            url=url,
            output_format="markdown",
            include_tables=True,
            include_links=True,
            favor_recall=True,
            config=cfg,
        )
    return md


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 3B — STATIC FILE PARSERS
# ─────────────────────────────────────────────────────────────────────────────

def _md_table(rows: List[List[str]]) -> str:
    """Convert list-of-rows (first = header) to a Markdown table."""
    if not rows:
        return ""
    lines = ["| " + " | ".join(str(c) for c in rows[0]) + " |",
             "| " + " | ".join("---" for _ in rows[0]) + " |"]
    for row in rows[1:]:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def _parse_pdf(data: bytes, url: str) -> str:
    try:
        text = _pdf_extract(io.BytesIO(data))
    except Exception as exc:
        log.error(f"[{url}] PDF extraction error: {exc}")
        return ""
    cleaned = (text or "").strip()
    if len(cleaned) < PDF_MIN_CHARS:
        log.warning(
            f"[{url}] WARN: Posible documento escaneado/requiere OCR. "
            f"Texto extraído: {len(cleaned)} chars."
        )
    return cleaned


def _parse_csv(data: bytes, url: str) -> str:
    try:
        df = pd.read_csv(io.BytesIO(data), dtype=str, on_bad_lines="skip")
        rows = [df.columns.tolist()] + df.fillna("").values.tolist()
        return _md_table(rows)
    except Exception as exc:
        log.error(f"[{url}] CSV parse error: {exc}")
        return ""


def _parse_xlsx(data: bytes, url: str) -> str:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        parts: List[str] = []
        for name in wb.sheetnames:
            ws = wb[name]
            rows = [[str(cell.value if cell.value is not None else "") for cell in row]
                    for row in ws.iter_rows()]
            parts.append(f"## Sheet: {name}\n\n{_md_table(rows)}")
        return "\n\n".join(parts)
    except Exception as exc:
        log.error(f"[{url}] XLSX parse error: {exc}")
        return ""


def _parse_docx(data: bytes, url: str) -> str:
    try:
        doc = DocxDocument(io.BytesIO(data))
        lines: List[str] = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            style = para.style.name if para.style else ""
            if "Heading 1" in style:
                lines.append(f"# {text}")
            elif "Heading 2" in style:
                lines.append(f"## {text}")
            elif "Heading 3" in style:
                lines.append(f"### {text}")
            elif "Heading" in style:
                lines.append(f"#### {text}")
            else:
                lines.append(text)
        return "\n\n".join(lines)
    except Exception as exc:
        log.error(f"[{url}] DOCX parse error: {exc}")
        return ""


def _parse_json(data: bytes, url: str) -> str:
    try:
        obj = json.loads(data.decode("utf-8", errors="replace"))
        lines: List[str] = []

        def flatten(node, prefix: str = "") -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    flatten(v, f"{prefix}.{k}" if prefix else k)
            elif isinstance(node, list):
                for i, v in enumerate(node[:1000]):
                    flatten(v, f"{prefix}[{i}]")
            else:
                lines.append(f"**{prefix}**: {node}")

        flatten(obj)
        return "\n".join(lines)
    except Exception as exc:
        log.error(f"[{url}] JSON parse error: {exc}")
        return ""


def _parse_xml(data: bytes, url: str) -> str:
    try:
        root = ET.fromstring(data.decode("utf-8", errors="replace"))
        lines: List[str] = []

        def walk(node, depth: int = 0) -> None:
            raw_tag = node.tag.split("}")[-1] if "}" in node.tag else node.tag
            attrs = " ".join(f'{k}="{v}"' for k, v in node.attrib.items())
            label = f"{raw_tag}({attrs})" if attrs else raw_tag
            heading = "#" * min(depth + 1, 6)
            text = (node.text or "").strip()
            lines.append(f"{heading} {label}" + (f"\n\n{text}" if text else ""))
            for child in node:
                walk(child, depth + 1)

        walk(root)
        return "\n\n".join(lines)
    except Exception as exc:
        log.error(f"[{url}] XML parse error: {exc}")
        return ""


def _parse_plain(data: bytes, url: str) -> str:
    return data.decode("utf-8", errors="replace")


_PARSERS = {
    ".pdf":  _parse_pdf,
    ".csv":  _parse_csv,
    ".xlsx": _parse_xlsx,
    ".xls":  _parse_xlsx,
    ".docx": _parse_docx,
    ".doc":  _parse_docx,
    ".json": _parse_json,
    ".xml":  _parse_xml,
    ".sql":  _parse_plain,
    ".log":  _parse_plain,
}


def parse_static(data: bytes, url: str) -> str:
    """Phase 3B: Dispatch to the correct parser by extension."""
    ext = _url_ext(url)
    parser = _PARSERS.get(ext, _parse_plain)
    return parser(data, url)


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 4 — MARKDOWN NORMALISATION (post-extraction cleanup)
# ─────────────────────────────────────────────────────────────────────────────

def normalise_markdown(text: str) -> str:
    """Phase 4: Strip redundant whitespace and control characters."""
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return text.strip()


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 5 — SAVE & CHUNK
# ─────────────────────────────────────────────────────────────────────────────

def _build_filename(url: str) -> str:
    parsed = urlparse(url)
    source = parsed.netloc or parsed.path[:40]
    safe = re.sub(r"[^\w\-]", "_", source).strip("_")[:60]
    ts = int(datetime.now().timestamp())
    return f"{safe}_{ts}"


def save_output(content: str, url: str, output_dir: Path) -> List[Path]:
    """Phase 5: Write to .txt. Chunk automatically if content exceeds 2 MB."""
    output_dir.mkdir(parents=True, exist_ok=True)
    base = _build_filename(url)
    encoded = content.encode("utf-8")
    saved: List[Path] = []

    if len(encoded) <= CHUNK_SIZE_BYTES:
        path = output_dir / f"{base}.txt"
        path.write_text(content, encoding="utf-8")
        saved.append(path)
    else:
        chunks = [
            encoded[i: i + CHUNK_SIZE_BYTES]
            for i in range(0, len(encoded), CHUNK_SIZE_BYTES)
        ]
        log.warning(
            f"[{url}] Content is {len(encoded) / 1_048_576:.1f} MB — "
            f"splitting into {len(chunks)} chunks (2 MB each)."
        )
        for idx, chunk in enumerate(chunks, 1):
            path = output_dir / f"{base}_part{idx:03d}.txt"
            path.write_bytes(chunk)
            saved.append(path)

    return saved


# ─────────────────────────────────────────────────────────────────────────────
# ORCHESTRATION
# ─────────────────────────────────────────────────────────────────────────────

async def _download(session: aiohttp.ClientSession, url: str) -> Optional[bytes]:
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as resp:
            resp.raise_for_status()
            return await resp.read()
    except Exception as exc:
        log.error(f"[{url}] Download failed: {exc}")
        return None


async def process_url(
    url: str,
    session: aiohttp.ClientSession,
    pw,
    semaphore: asyncio.Semaphore,
    output_dir: Path,
) -> None:
    log.info(f"▶ Processing: {url}")
    route = await route_url(session, url)
    markdown: Optional[str] = None

    if route == "static":
        log.info(f"[{url}] Route → PHASE 3B (static file)")
        data = await _download(session, url)
        if data is None:
            return
        markdown = parse_static(data, url)
    else:
        log.info(f"[{url}] Route → PHASE 2 (browser scrape)")
        html = await scrape_html(url, pw, semaphore)
        if not html:
            log.error(f"[{url}] No HTML retrieved. Aborting.")
            return
        log.info(f"[{url}] → PHASE 3A (heuristic extraction)")
        markdown = extract_from_html(html, url)

    if not markdown or not markdown.strip():
        log.error(f"[{url}] Extraction produced empty content. Nothing saved.")
        return

    markdown = normalise_markdown(markdown)
    saved = save_output(markdown, url, output_dir)
    for path in saved:
        log.info(f"[{url}] ✓ Saved → {path}  ({path.stat().st_size / 1024:.1f} KB)")


async def run(urls: List[str], output_dir: Path, max_browsers: int) -> None:
    semaphore = asyncio.Semaphore(max_browsers)
    connector = aiohttp.TCPConnector(ssl=False)
    headers = {"User-Agent": random.choice(USER_AGENTS)}

    async with Stealth().use_async(async_playwright()) as pw:
        async with aiohttp.ClientSession(connector=connector, headers=headers) as session:
            tasks = [
                process_url(url, session, pw, semaphore, output_dir)
                for url in urls
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for url, result in zip(urls, results):
                if isinstance(result, Exception):
                    log.error(f"[{url}] Unhandled exception: {result}")


# ─────────────────────────────────────────────────────────────────────────────
# PUBLIC API — importable from other scripts
# ─────────────────────────────────────────────────────────────────────────────

async def fetch_html_async(url: str) -> Optional[str]:
    """
    Programmatic async API: fetch raw HTML from a URL using Playwright stealth.
    Returns None on failure. Use for link discovery prior to text extraction.
    """
    semaphore = asyncio.Semaphore(1)
    try:
        async with Stealth().use_async(async_playwright()) as pw:
            return await scrape_html(url, pw, semaphore)
    except Exception as exc:
        log.warning(f"[fetch_html_async] {url}: {exc}")
        return None


async def extract_text_async(url: str) -> str:
    """
    Programmatic async API: scrape a URL and return clean Markdown text.

    Designed to be awaited from an external async context (e.g. company_profiler.py).
    Creates its own Playwright + aiohttp session internally; never saves to disk.
    Returns an empty string on any failure.
    """
    semaphore = asyncio.Semaphore(1)
    connector = aiohttp.TCPConnector(ssl=False)
    headers = {"User-Agent": random.choice(USER_AGENTS)}
    result = ""
    try:
        async with Stealth().use_async(async_playwright()) as pw:
            async with aiohttp.ClientSession(connector=connector, headers=headers) as session:
                route = await route_url(session, url)
                if route == "static":
                    data = await _download(session, url)
                    if data:
                        result = normalise_markdown(parse_static(data, url))
                else:
                    html = await scrape_html(url, pw, semaphore)
                    if html:
                        md = extract_from_html(html, url)
                        if md:
                            result = normalise_markdown(md)
    except Exception as exc:
        log.warning(f"[extract_text_async] {url}: {exc}")
    return result


# ─────────────────────────────────────────────────────────────────────────────
# CLI ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Async multi-format web scraper with stealth browser and heuristic extraction.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python scraper_text.py https://example.com\n"
            "  python scraper_text.py --urls-file targets.txt --output-dir ./out\n"
            "  python scraper_text.py https://a.com https://b.com --max-browsers 3"
        ),
    )
    p.add_argument("urls", nargs="*", metavar="URL", help="URLs to scrape.")
    p.add_argument("--urls-file", metavar="FILE", help="File with one URL per line.")
    p.add_argument(
        "--output-dir", metavar="DIR", default=str(DEFAULT_OUTPUT_DIR),
        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR}).",
    )
    p.add_argument(
        "--max-browsers", type=int, default=DEFAULT_MAX_BROWSERS, metavar="N",
        help=f"Max concurrent browser instances (default: {DEFAULT_MAX_BROWSERS}).",
    )
    return p


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    all_urls: List[str] = list(args.urls)
    if args.urls_file:
        fp = Path(args.urls_file)
        if not fp.exists():
            parser.error(f"--urls-file not found: {fp}")
        with fp.open(encoding="utf-8") as f:
            all_urls.extend(
                line.strip() for line in f if line.strip() and not line.startswith("#")
            )

    if not all_urls:
        parser.error("Provide at least one URL via argument or --urls-file.")

    out_dir = Path(args.output_dir)
    setup_logging(out_dir)

    log.info(
        f"Scraper started | URLs: {len(all_urls)} | "
        f"Max browsers: {args.max_browsers} | Output: {out_dir.resolve()}"
    )
    asyncio.run(run(all_urls, out_dir, args.max_browsers))
    log.info("Scraper finished.")


if __name__ == "__main__":
    main()
