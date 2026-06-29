#!/usr/bin/env python3
"""
sitemap_counter.py — Async sitemap discovery, parsing, and URL counter.

Phases:
    1  → Discover sitemap URL(s) via robots.txt → fallback paths
    2  → Fetch & detect type: sitemapindex vs urlset (handles .gz transparently)
    3A → Index: classify sub-sitemaps by category, count each concurrently
    3B → Direct urlset: streaming count via iterparse
    4  → Aggregate breakdown + print report + save JSON

Usage:
    python sitemap_counter.py example.com
    python sitemap_counter.py https://example.com/sitemap.xml
    python sitemap_counter.py example.com --output ./results/report.json

Install:
    pip install httpx lxml   (both already in requirements.txt)
"""

import argparse
import asyncio
import gzip
import io
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from lxml import etree

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

DEFAULT_CONCURRENCY = 10
DEFAULT_TIMEOUT = 15
MAX_REDIRECTS = 5
MAX_INDEX_DEPTH = 2
MAX_RETRIES = 3
RETRY_BACKOFF = 2.0       # seconds; doubles each attempt: 2s, 4s, 8s

SITEMAP_FALLBACKS = [
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/sitemap.xml.gz",
    "/wp-sitemap.xml",
    "/sitemap/sitemap-index.xml",
    "/sitemap/index.xml",
]

GZIP_MAGIC = b"\x1f\x8b"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# ─────────────────────────────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────────────────────────────

log: logging.Logger = logging.getLogger("sitemap_counter")


def setup_logging(log_path: Optional[Path] = None) -> None:
    handlers: list = [logging.StreamHandler(sys.stdout)]
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)-8s] %(message)s",
        handlers=handlers,
    )


# ─────────────────────────────────────────────────────────────────────────────
# CATEGORY CLASSIFICATION — FLEXIBLE REGEX
# ─────────────────────────────────────────────────────────────────────────────
# Ordered from most-specific to least-specific to avoid misclassification.

_CATEGORY_RULES: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"product[-_]?categor|product[-_]?cat", re.I), "product-category"),
    (re.compile(r"\bproduct", re.I),  "product"),
    (re.compile(r"\bpost",    re.I),  "post"),
    (re.compile(r"\bpage",    re.I),  "page"),
    (re.compile(r"\bcategor", re.I),  "category"),
    (re.compile(r"\btag\b",   re.I),  "tag"),
    (re.compile(r"\bauthor",  re.I),  "author"),
    (re.compile(r"\bnews",    re.I),  "news"),
    (re.compile(r"\bvideo",   re.I),  "video"),
    (re.compile(r"\bimage",   re.I),  "image"),
    (re.compile(r"\bevent",   re.I),  "event"),
    (re.compile(r"\bjob",     re.I),  "job"),
]


def classify_sitemap_url(url: str) -> str:
    """
    Classify a sub-sitemap URL by scanning its path for known keywords.
    Handles Yoast (post-sitemap.xml), RankMath (post-sitemap1.xml),
    and folder-based formats (/sitemap/posts.xml).
    """
    path = urlparse(url).path
    for pattern, category in _CATEGORY_RULES:
        if pattern.search(path):
            return category
    return "misc"


# ─────────────────────────────────────────────────────────────────────────────
# XML UTILITIES — NAMESPACE-AGNOSTIC, STREAMING
# ─────────────────────────────────────────────────────────────────────────────

def _local(tag: str) -> str:
    """Strip XML namespace prefix:  {http://...}loc  →  loc."""
    return tag.split("}")[-1] if "}" in tag else tag


def _decompress(data: bytes) -> bytes:
    """Transparently decompress gzip payloads regardless of Content-Encoding."""
    return gzip.decompress(data) if data[:2] == GZIP_MAGIC else data


def _root_type(data: bytes) -> Optional[str]:
    """Return 'sitemapindex' | 'urlset' | None from the XML root tag."""
    try:
        root = etree.fromstring(data)
        return _local(root.tag)
    except etree.XMLSyntaxError:
        return None


def _extract_index_locs(data: bytes) -> List[str]:
    """Extract every <loc> URL from a <sitemapindex> document."""
    locs: List[str] = []
    try:
        root = etree.fromstring(data)
        for child in root:
            if _local(child.tag) == "sitemap":
                for node in child:
                    if _local(node.tag) == "loc" and node.text:
                        locs.append(node.text.strip())
    except etree.XMLSyntaxError as exc:
        log.error(f"XML parse error in sitemap index: {exc}")
    return locs


def _count_urls_streaming(data: bytes) -> int:
    """
    Count <url> elements via lxml iterparse (streaming).
    elem.clear() releases parsed nodes immediately — safe for 50 MB sitemaps.
    recover=True tolerates minor XML malformations found in real-world sitemaps.
    """
    count = 0
    try:
        ctx = etree.iterparse(io.BytesIO(data), events=("end",), recover=True)
        for _event, elem in ctx:
            if _local(elem.tag) == "url":
                count += 1
                elem.clear()
    except etree.XMLSyntaxError as exc:
        log.error(f"XML parse error while counting: {exc}")
    return count


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 1 — SITEMAP DISCOVERY
# ─────────────────────────────────────────────────────────────────────────────

def _with_scheme(s: str) -> str:
    return s if "://" in s else "https://" + s


async def _get(client: httpx.AsyncClient, url: str) -> Optional[bytes]:
    """Silent GET → bytes, or None on any error."""
    try:
        resp = await client.get(url)
        if resp.status_code == 200:
            return resp.content
    except Exception:
        pass
    return None


async def _get_with_retry(
    client: httpx.AsyncClient,
    url: str,
    max_retries: int = MAX_RETRIES,
) -> Optional[httpx.Response]:
    """GET with automatic retry on 5xx (transient server failures)."""
    for attempt in range(1, max_retries + 1):
        try:
            resp = await client.get(url)
            if resp.status_code < 500:
                return resp
            log.warning(
                f"HTTP {resp.status_code} on attempt {attempt}/{max_retries}: {url}"
            )
        except Exception as exc:
            log.warning(
                f"Request error on attempt {attempt}/{max_retries} for {url}: {exc}"
            )
        if attempt < max_retries:
            delay = RETRY_BACKOFF ** attempt
            log.info(f"Retrying in {delay:.0f}s …")
            await asyncio.sleep(delay)
    log.error(f"All {max_retries} attempts failed: {url}")
    return None


async def discover_sitemaps(client: httpx.AsyncClient, target: str) -> List[str]:
    """
    Phase 1: Return sitemap URL list.
      • If target already points to a file → return as-is.
      • Otherwise: parse robots.txt, then try fallback paths.
    """
    base = _with_scheme(target)
    parsed = urlparse(base)

    if parsed.path.rstrip("/") not in ("", "/") and "." in parsed.path.split("/")[-1]:
        log.info(f"Direct sitemap URL: {base}")
        return [base]

    origin = f"{parsed.scheme}://{parsed.netloc}"

    robots = await _get(client, f"{origin}/robots.txt")
    if robots:
        found = re.findall(r"(?i)^Sitemap:\s*(.+)$", robots.decode("utf-8", errors="replace"), re.MULTILINE)
        found = [s.strip() for s in found if s.strip()]
        if found:
            log.info(f"robots.txt → {len(found)} sitemap(s): {found}")
            return found

    log.info("Nothing in robots.txt — trying fallback paths.")
    for path in SITEMAP_FALLBACKS:
        url = origin + path
        data = await _get(client, url)
        if data:
            log.info(f"Found at fallback: {url}")
            return [url]

    log.error(f"No sitemap discovered for {target}")
    return []


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 3A — FETCH AND COUNT A SINGLE urlset (used concurrently)
# ─────────────────────────────────────────────────────────────────────────────

async def _fetch_and_count(
    url: str,
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
) -> Tuple[str, int]:
    """Fetch one urlset sub-sitemap; return (category, count)."""
    async with semaphore:
        category = classify_sitemap_url(url)
        resp = await _get_with_retry(client, url)
        if resp is None:
            log.warning(f"  [{category}] SKIP (all retries exhausted) ← {url}")
            return category, 0
        if resp.status_code != 200:
            log.warning(
                f"  [{category}] SKIP HTTP {resp.status_code} ← {url}"
            )
            return category, 0
        try:
            data = _decompress(resp.content)
            count = _count_urls_streaming(data)
            log.info(f"  [{category}] {count:>7,} URLs  ← {url}")
            return category, count
        except Exception as exc:
            log.warning(f"  [{category}] Parse error ← {url}  ({exc})")
            return category, 0


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 2 + 3 — PROCESS ONE SITEMAP (recursive-safe)
# ─────────────────────────────────────────────────────────────────────────────

async def process_sitemap(
    url: str,
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    depth: int = 0,
) -> Dict[str, int]:
    """Fetch + classify + count. Returns {category: count}."""
    if depth > MAX_INDEX_DEPTH:
        log.warning(f"Max index depth ({MAX_INDEX_DEPTH}) reached: {url}")
        return {}

    async with semaphore:
        resp = await _get_with_retry(client, url)
        if resp is None:
            log.error(f"All retries exhausted for root sitemap: {url}")
            return {}
        if resp.status_code != 200:
            log.error(f"HTTP {resp.status_code} fetching root sitemap: {url}")
            return {}
        try:
            data = _decompress(resp.content)
        except Exception as exc:
            log.error(f"Decompression failed for {url}: {exc}")
            return {}

    kind = _root_type(data)

    if kind == "sitemapindex":
        sub_urls = _extract_index_locs(data)
        log.info(f"Sitemap index with {len(sub_urls)} sub-sitemap(s): {url}")
        pairs = await asyncio.gather(*[_fetch_and_count(u, client, semaphore) for u in sub_urls])
        breakdown: Dict[str, int] = {}
        for cat, cnt in pairs:
            breakdown[cat] = breakdown.get(cat, 0) + cnt
        return breakdown

    if kind == "urlset":
        count = _count_urls_streaming(data)
        cat = classify_sitemap_url(url)
        log.info(f"Single urlset → {count:,} URLs: {url}")
        return {cat: count}

    log.warning(f"Unrecognised root element '{kind}': {url}")
    return {}


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 4 — AGGREGATE AND OUTPUT
# ─────────────────────────────────────────────────────────────────────────────

def build_report(domain: str, breakdown: Dict[str, int]) -> dict:
    return {
        "domain": domain,
        "total_urls": sum(breakdown.values()),
        "desglose": dict(sorted(breakdown.items(), key=lambda x: x[1], reverse=True)),
    }


def print_report(report: dict) -> None:
    total = report["total_urls"]
    print("\n" + "─" * 52)
    print(f"  Dominio    : {report['domain']}")
    print(f"  Total URLs : {total:,}")
    if report["desglose"]:
        print("  Desglose   :")
        for cat, count in report["desglose"].items():
            pct = count / total * 100 if total else 0
            print(f"    {cat:<22} {count:>8,}   ({pct:.1f}%)")
    print("─" * 52 + "\n")


def save_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info(f"Report saved → {path}")


# ─────────────────────────────────────────────────────────────────────────────
# ORCHESTRATION
# ─────────────────────────────────────────────────────────────────────────────

async def run(
    target: str,
    concurrency: int,
    timeout: int,
    output_path: Optional[Path],
) -> None:
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
        timeout=float(timeout),
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate, br"},
        verify=False,
    ) as client:
        sitemap_urls = await discover_sitemaps(client, target)
        if not sitemap_urls:
            return

        combined: Dict[str, int] = {}
        for surl in sitemap_urls:
            for cat, cnt in (await process_sitemap(surl, client, semaphore)).items():
                combined[cat] = combined.get(cat, 0) + cnt

    domain = urlparse(_with_scheme(target)).netloc or target
    report = build_report(domain, combined)
    print_report(report)

    if output_path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = re.sub(r"[^\w\-]", "_", domain)
        output_path = Path(f"sitemap_{safe}_{ts}.json")
    save_report(report, output_path)


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Async sitemap discovery, parsing, and URL counter.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python sitemap_counter.py example.com\n"
            "  python sitemap_counter.py https://example.com/sitemap.xml\n"
            "  python sitemap_counter.py example.com --output ./results/report.json\n"
            "  python sitemap_counter.py example.com --concurrency 5 --timeout 20"
        ),
    )
    parser.add_argument("target",
                        help="Domain (e.g. example.com) or direct sitemap URL.")
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY, metavar="N",
                        help=f"Max concurrent sitemap fetches (default: {DEFAULT_CONCURRENCY}).")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, metavar="SEC",
                        help=f"HTTP timeout per request in seconds (default: {DEFAULT_TIMEOUT}).")
    parser.add_argument("--output", metavar="FILE",
                        help="Path to save the JSON report (default: auto-named in current dir).")
    args = parser.parse_args()

    out_path = Path(args.output) if args.output else None
    log_dir = out_path.parent if out_path else Path(".")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_target = re.sub(r"[^\w\-]", "_", args.target)[:40]
    log_path = log_dir / f"sitemap_{safe_target}_{ts}.log"
    setup_logging(log_path)
    log.info(f"Log file: {log_path.resolve()}")
    asyncio.run(run(
        args.target,
        args.concurrency,
        args.timeout,
        out_path,
    ))


if __name__ == "__main__":
    main()
