#!/usr/bin/env python3
"""
tech_spy.py — Async bulk technology fingerprinter.

Phases:
    1  → Load & pre-compile all regex signatures from tech_signatures.json (once)
    2  → Ingest URLs from CLI args, --urls-file (.txt or .csv), or stdin
    3  → Async scan engine: httpx + asyncio.Semaphore, no headless browsers
    4  → Structured output: JSON and/or CSV with per-URL technology list

Usage:
    python tech_spy.py https://example.com https://shopify.com
    python tech_spy.py --urls-file targets.txt
    python tech_spy.py --urls-file urls.csv --concurrency 50 --output-dir ./results

Install:
    pip install httpx
"""

import argparse
import asyncio
import csv
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Tuple

import httpx

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

SIGNATURES_FILE = Path(__file__).parent / "tech_signatures.json"
DEFAULT_CONCURRENCY = 100
DEFAULT_TIMEOUT = 10             # seconds per request
MAX_REDIRECTS = 3
MIN_HTML_BYTES = 500             # smaller → flag as empty/js-redirect
DEFAULT_OUTPUT_DIR = Path(".")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# ─────────────────────────────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────────────────────────────

log: logging.Logger = logging.getLogger("tech_spy")


def setup_logging(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / f"tech_spy_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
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
# PHASE 1 — LOAD & COMPILE SIGNATURES
# ─────────────────────────────────────────────────────────────────────────────

CompiledSig = Tuple[str, Any]                              # ("string"|"regex", value)
CompiledSigs = Dict[str, Tuple[str, List[CompiledSig]]]    # tech → (category, [sigs])


def load_signatures(path: Path) -> CompiledSigs:
    """Load tech_signatures.json and pre-compile every pattern exactly once."""
    with path.open(encoding="utf-8") as f:
        raw: Dict[str, Any] = json.load(f)

    compiled: CompiledSigs = {}
    for tech, meta in raw.items():
        category = meta.get("category", "Unknown")
        patterns: List[CompiledSig] = []
        for p in meta.get("patterns", []):
            p_type = p.get("type")
            if p_type == "string":
                patterns.append(("string", p["value"].lower()))
            elif p_type == "regex":
                flags = re.IGNORECASE if p.get("ignorecase", True) else 0
                try:
                    patterns.append(("regex", re.compile(p["value"], flags)))
                except re.error as exc:
                    log.warning(f"Invalid regex for '{tech}': {p['value']} — {exc}")
        if patterns:
            compiled[tech] = (category, patterns)

    log.info(f"Loaded {len(compiled)} technology signatures from '{path.name}'")
    return compiled


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 3 — SCAN ENGINE
# ─────────────────────────────────────────────────────────────────────────────

class ScanResult(NamedTuple):
    url: str
    final_url: str
    status: str
    technologies: List[str]
    categories: List[str]


def detect_technologies(
    html: str, html_lower: str, compiled: CompiledSigs
) -> Tuple[List[str], List[str]]:
    """
    Iterate compiled signatures.
    String sigs → search lowercased HTML (fast, no false positives from regex overhead).
    Regex sigs  → search original HTML (preserves case-sensitive patterns).
    Break on first match per technology to avoid redundant CPU work.
    """
    techs: List[str] = []
    cats: List[str] = []
    for tech, (category, sigs) in compiled.items():
        for sig_type, sig_val in sigs:
            matched = (
                sig_val in html_lower
                if sig_type == "string"
                else bool(sig_val.search(html))
            )
            if matched:
                techs.append(tech)
                if category not in cats:
                    cats.append(category)
                break
    return techs, cats


async def scan_url(
    url: str,
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    compiled: CompiledSigs,
) -> ScanResult:
    async with semaphore:
        try:
            resp = await client.get(url)
            final_url = str(resp.url)
            html = resp.text
            byte_size = len(html.encode("utf-8", errors="replace"))

            if byte_size < MIN_HTML_BYTES:
                log.warning(
                    f"[{url}] Página vacía o redirección JS "
                    f"({byte_size} bytes) → {final_url}"
                )
                return ScanResult(url, final_url, "warn:empty_page", [], [])

            html_lower = html.lower()
            techs, cats = detect_technologies(html, html_lower, compiled)
            log.info(f"[{url}] ✓  {len(techs)} tech(s): {', '.join(techs) or 'none'}")
            return ScanResult(url, final_url, "success", techs, cats)

        except httpx.TimeoutException:
            log.warning(f"[{url}] error:timeout")
            return ScanResult(url, url, "error:timeout", [], [])
        except httpx.TooManyRedirects:
            log.warning(f"[{url}] error:too_many_redirects")
            return ScanResult(url, url, "error:too_many_redirects", [], [])
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            log.warning(f"[{url}] error:http_{code}")
            return ScanResult(url, url, f"error:http_{code}", [], [])
        except Exception as exc:
            log.warning(f"[{url}] error:{type(exc).__name__}: {exc}")
            return ScanResult(url, url, f"error:{type(exc).__name__}", [], [])


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 4 — SAVE RESULTS
# ─────────────────────────────────────────────────────────────────────────────

def save_json(results: List[ScanResult], path: Path) -> None:
    data = [
        {
            "url": r.url,
            "final_url": r.final_url,
            "status": r.status,
            "technologies": r.technologies,
            "categories": r.categories,
        }
        for r in results
    ]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info(f"JSON saved → {path}")


def save_csv(results: List[ScanResult], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["url", "final_url", "status", "technologies", "categories"])
        for r in results:
            writer.writerow([
                r.url,
                r.final_url,
                r.status,
                "|".join(r.technologies),
                "|".join(r.categories),
            ])
    log.info(f"CSV saved → {path}")


# ─────────────────────────────────────────────────────────────────────────────
# ORCHESTRATION
# ─────────────────────────────────────────────────────────────────────────────

async def run(
    urls: List[str],
    compiled: CompiledSigs,
    concurrency: int,
    timeout: int,
    output_dir: Path,
    fmt: str,
) -> None:
    semaphore = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(
        max_connections=concurrency,
        max_keepalive_connections=max(concurrency // 2, 10),
    )

    async with httpx.AsyncClient(
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
        timeout=float(timeout),
        headers={"User-Agent": USER_AGENT},
        limits=limits,
        verify=False,
    ) as client:
        tasks = [scan_url(url, client, semaphore, compiled) for url in urls]
        results: List[ScanResult] = await asyncio.gather(*tasks)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir.mkdir(parents=True, exist_ok=True)
    if fmt in ("json", "both"):
        save_json(results, output_dir / f"tech_spy_{ts}.json")
    if fmt in ("csv", "both"):
        save_csv(results, output_dir / f"tech_spy_{ts}.csv")

    total = len(results)
    success = sum(1 for r in results if r.status == "success")
    errors = sum(1 for r in results if r.status.startswith("error"))
    warns = total - success - errors
    log.info(
        f"Finished — {total} URLs | "
        f"{success} success | {errors} errors | {warns} warnings"
    )


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 2 — URL INGESTION
# ─────────────────────────────────────────────────────────────────────────────

def _normalise_url(url: str) -> str:
    """Prepend https:// if the URL has no scheme."""
    if url and "://" not in url:
        return "https://" + url
    return url


def _read_urls_file(path: Path) -> List[str]:
    urls: List[str] = []
    with path.open(encoding="utf-8") as f:
        if path.suffix.lower() == ".csv":
            reader = csv.reader(f)
            for row in reader:
                if row and row[0].strip() and not row[0].strip().startswith("#"):
                    urls.append(_normalise_url(row[0].strip()))
        else:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    urls.append(_normalise_url(line))
    return urls


# ─────────────────────────────────────────────────────────────────────────────
# CLI ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Async bulk technology fingerprinter — no headless browsers.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python tech_spy.py https://example.com https://shopify.com\n"
            "  python tech_spy.py --urls-file targets.txt --concurrency 50\n"
            "  python tech_spy.py --urls-file urls.csv --format both --output-dir ./results"
        ),
    )
    p.add_argument("urls", nargs="*", metavar="URL", help="URLs to fingerprint.")
    p.add_argument("--urls-file", metavar="FILE",
                   help="Text or CSV file with one URL per line.")
    p.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY, metavar="N",
                   help=f"Max simultaneous HTTP requests (default: {DEFAULT_CONCURRENCY}).")
    p.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, metavar="SEC",
                   help=f"Request timeout in seconds (default: {DEFAULT_TIMEOUT}).")
    p.add_argument("--format", choices=["json", "csv", "both"], default="both",
                   help="Output format (default: both).")
    p.add_argument("--output-dir", metavar="DIR", default=str(DEFAULT_OUTPUT_DIR),
                   help="Directory for result files (default: current dir).")
    p.add_argument("--signatures", metavar="FILE", default=str(SIGNATURES_FILE),
                   help="Path to tech_signatures.json (default: same directory as script).")
    return p


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    all_urls: List[str] = [_normalise_url(u) for u in args.urls]
    if args.urls_file:
        fp = Path(args.urls_file)
        if not fp.exists():
            parser.error(f"--urls-file not found: {fp}")
        all_urls.extend(_read_urls_file(fp))

    if not all_urls:
        parser.error("Provide at least one URL via argument or --urls-file.")

    out_dir = Path(args.output_dir)
    setup_logging(out_dir)

    sig_path = Path(args.signatures)
    if not sig_path.exists():
        log.error(f"Signatures file not found: {sig_path}")
        sys.exit(1)

    compiled = load_signatures(sig_path)
    log.info(
        f"Scanning {len(all_urls)} URL(s) | "
        f"Concurrency: {args.concurrency} | Timeout: {args.timeout}s"
    )
    asyncio.run(run(all_urls, compiled, args.concurrency, args.timeout, out_dir, args.format))


if __name__ == "__main__":
    main()
