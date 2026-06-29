"""
bulk_columns.py — Intelligent column detection for bulk uploads.

Given an uploaded .xlsx / .csv, we don't trust the header names (they can be
anything: "linkedin_url", "LinkedIn Profile", "URL personal", "Perfil", etc.).
Instead we score every column by the *content* of its cells:

    - LinkedIn column  → fraction of cells matching a linkedin.com/in/ profile URL
    - Website column   → fraction of cells that look like a domain/URL but are NOT
                         a linkedin URL (website is OPTIONAL, cells can be empty)

The column with the best score above a threshold wins. The frontend shows these
suggestions and lets the user override via dropdowns before starting the job.
"""

import io
import re
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

# ── Patterns ─────────────────────────────────────────────────────────────────
LINKEDIN_PROFILE_RE = re.compile(r"linkedin\.com/in/[^/\s?#]+", re.IGNORECASE)
LINKEDIN_ANY_RE = re.compile(r"linkedin\.com", re.IGNORECASE)
# A loose domain/URL matcher: optional scheme, optional www, label(s).tld
DOMAIN_RE = re.compile(
    r"^\s*(?:https?://)?(?:www\.)?[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\.?(?:/\S*)?\s*$",
    re.IGNORECASE,
)

MIN_SCORE = 0.5  # at least half of the non-empty cells must match


def _is_empty(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and pd.isna(v):
        return True
    s = str(v).strip()
    return s == "" or s.lower() in ("nan", "none", "null")


def _cell_str(v: Any) -> str:
    return "" if _is_empty(v) else str(v).strip()


# ── File loading ───────────────────────────────────────────────────────────────

def load_dataframe(file_bytes: bytes, ext: str) -> pd.DataFrame:
    """Load a .xlsx or .csv into a DataFrame, all values as strings where possible."""
    ext = (ext or "").lower().lstrip(".")
    if ext in ("xlsx", "xls"):
        df = pd.read_excel(io.BytesIO(file_bytes), dtype=object)
    elif ext == "csv":
        # Try utf-8 first, fall back to latin-1; sniff separator
        try:
            df = pd.read_csv(io.BytesIO(file_bytes), dtype=object, sep=None, engine="python")
        except Exception:
            df = pd.read_csv(io.BytesIO(file_bytes), dtype=object, encoding="latin-1", sep=None, engine="python")
    else:
        raise ValueError(f"Formato no soportado: .{ext}. Usa .xlsx o .csv")
    # Normalise column names to strings
    df.columns = [str(c) for c in df.columns]
    return df


# ── Scoring ────────────────────────────────────────────────────────────────────

def _score_linkedin(values: List[Any]) -> Tuple[float, int]:
    non_empty = [_cell_str(v) for v in values if not _is_empty(v)]
    if not non_empty:
        return 0.0, 0
    matches = sum(1 for v in non_empty if LINKEDIN_PROFILE_RE.search(v))
    return matches / len(non_empty), matches


def _score_website(values: List[Any]) -> Tuple[float, int]:
    non_empty = [_cell_str(v) for v in values if not _is_empty(v)]
    if not non_empty:
        return 0.0, 0
    matches = sum(
        1 for v in non_empty
        if DOMAIN_RE.match(v) and not LINKEDIN_ANY_RE.search(v)
    )
    return matches / len(non_empty), matches


def detect_columns(df: pd.DataFrame, preview_rows: int = 5) -> Dict[str, Any]:
    """Analyse every column and suggest the LinkedIn + Website columns."""
    columns = list(df.columns)
    column_stats: List[Dict[str, Any]] = []

    for col in columns:
        values = df[col].tolist()
        li_score, li_matches = _score_linkedin(values)
        web_score, web_matches = _score_website(values)
        non_empty = sum(1 for v in values if not _is_empty(v))
        column_stats.append({
            "name": col,
            "non_empty": non_empty,
            "linkedin_score": round(li_score, 3),
            "linkedin_matches": li_matches,
            "website_score": round(web_score, 3),
            "website_matches": web_matches,
        })

    # Best LinkedIn column (required)
    li_candidates = [c for c in column_stats if c["linkedin_score"] >= MIN_SCORE]
    li_candidates.sort(key=lambda c: (c["linkedin_score"], c["linkedin_matches"]), reverse=True)
    linkedin_column = li_candidates[0]["name"] if li_candidates else None

    # Best Website column (optional) — exclude the chosen linkedin column
    web_candidates = [
        c for c in column_stats
        if c["website_score"] >= MIN_SCORE and c["name"] != linkedin_column
    ]
    web_candidates.sort(key=lambda c: (c["website_score"], c["website_matches"]), reverse=True)
    website_column = web_candidates[0]["name"] if web_candidates else None

    # Build a small preview (list of row dicts)
    preview = df.head(preview_rows).where(pd.notna(df.head(preview_rows)), None).to_dict("records")
    # Stringify preview cells for safe JSON
    preview = [{k: _cell_str(v) or None for k, v in row.items()} for row in preview]

    return {
        "columns": columns,
        "column_stats": column_stats,
        "suggested_linkedin_column": linkedin_column,
        "suggested_website_column": website_column,
        "total_rows": int(len(df)),
        "preview": preview,
    }


def normalise_domain(raw: str) -> str:
    raw = (raw or "").strip()
    raw = re.sub(r"^https?://", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"^www\.", "", raw, flags=re.IGNORECASE)
    raw = raw.split("/")[0].split("?")[0].split("#")[0]
    return raw.strip().lower()


def is_valid_linkedin(value: str) -> bool:
    return bool(LINKEDIN_PROFILE_RE.search(value or ""))


def build_rows(
    df: pd.DataFrame,
    linkedin_column: str,
    website_column: Optional[str],
) -> List[Dict[str, Any]]:
    """Turn the dataframe into the per-row job objects used by the worker."""
    rows: List[Dict[str, Any]] = []
    for idx, record in enumerate(df.to_dict("records")):
        # original data, JSON-safe
        data = {k: _cell_str(v) or None for k, v in record.items()}
        li_raw = _cell_str(record.get(linkedin_column))
        domain = ""
        if website_column:
            domain = normalise_domain(_cell_str(record.get(website_column)))

        valid = is_valid_linkedin(li_raw)
        rows.append({
            "index": idx,
            "data": data,
            "linkedin_url": li_raw,
            "domain": domain,
            "status": "pending" if valid else "skipped",
            "analysis_id": None,
            "error": None if valid else "URL de LinkedIn inválida o vacía",
            "duration": None,
        })
    return rows
