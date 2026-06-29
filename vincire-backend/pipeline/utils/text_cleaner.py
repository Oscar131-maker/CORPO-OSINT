"""
text_cleaner.py — Pre-clean OSINT report text before AI analysis.

Parses the structured OSINT report, filters out low-relevance entries,
truncates oversized blocks, and returns a leaner text for map-reduce.
"""

import ast
import re
from typing import Dict, List


_SEPARATOR_RE = re.compile(r"\n-{10,}\n")
_VARS_RE = re.compile(r"^# Variables:\s*(\{.+\})", re.MULTILINE)
_MAX_ENTRY_CHARS = 8_000  # Max chars per entry to send to AI


def _extract_vars(text: str) -> Dict[str, str]:
    """Extract the variables dict from the OSINT report header."""
    m = _VARS_RE.search(text[:1000])
    if not m:
        return {}
    try:
        return ast.literal_eval(m.group(1))
    except Exception:
        return {}


def _build_keywords(vars_: Dict[str, str]) -> List[str]:
    """Build relevance keywords from OSINT variables (longest first)."""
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
    return kw


def _count_mentions(text: str, keywords: List[str]) -> int:
    text_lower = text.lower()
    return sum(text_lower.count(kw.lower()) for kw in keywords if kw)


def _extract_relevant_paragraphs(text: str, keywords: List[str], context: int = 2) -> str:
    """Keep only paragraphs near keyword matches."""
    paragraphs = text.split("\n\n")
    if len(paragraphs) <= 6:
        return text

    matched = set()
    kw_lower = [kw.lower() for kw in keywords if kw]
    for i, para in enumerate(paragraphs):
        if any(kw in para.lower() for kw in kw_lower):
            for j in range(max(0, i - context), min(len(paragraphs), i + context + 1)):
                matched.add(j)

    if not matched:
        return text[:2000]

    parts = []
    prev = -2
    for idx in sorted(matched):
        if idx > prev + 1:
            parts.append("[...]")
        parts.append(paragraphs[idx])
        prev = idx
    return "\n\n".join(parts)


def preclean_osint_text(text: str) -> str:
    """
    Pre-clean an OSINT report file for AI analysis.

    1. Extracts target variables from the file header.
    2. Splits text into entry blocks by separator lines.
    3. Discards entries with zero keyword mentions (in long blocks).
    4. Extracts only relevant paragraphs from long entries.
    5. Truncates oversized entries.

    Returns cleaned text ready for chunking and AI analysis.
    """
    vars_ = _extract_vars(text)
    if not vars_:
        return text  # Can't clean without knowing the target

    keywords = _build_keywords(vars_)
    if not keywords:
        return text

    # Split into entry blocks
    blocks = _SEPARATOR_RE.split(text)
    if len(blocks) <= 1:
        return text  # No structured entries, return as-is

    cleaned_blocks = []
    discarded = 0

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        word_count = len(block.split())

        # Keep short blocks (headers, metadata) always
        if word_count <= 100:
            cleaned_blocks.append(block)
            continue

        # Check relevance for long blocks
        mentions = _count_mentions(block, keywords)
        if mentions < 2 and word_count > 150:
            discarded += 1
            continue

        # XML/RSS detection
        stripped_start = block.strip()[:300]
        if stripped_start.startswith("<?xml") or stripped_start.startswith("<rss"):
            discarded += 1
            continue

        # Extract relevant paragraphs from large blocks
        if word_count > 300:
            block = _extract_relevant_paragraphs(block, keywords)

        # Hard truncate if still too long
        if len(block) > _MAX_ENTRY_CHARS:
            block = block[:_MAX_ENTRY_CHARS] + "\n[... entrada truncada para análisis ...]"

        cleaned_blocks.append(block)

    result = "\n------------------------\n\n".join(cleaned_blocks)
    return result
