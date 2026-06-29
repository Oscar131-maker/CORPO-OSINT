"""
company_cache.py — Persistent on-disk cache for company-level intelligence.

In bulk runs, many profiles share the same company. This module avoids
re-running Phase 4 (company profiler), Phase 5 EMPRESA dorks, and Phase 7
(empresa analysis) for the same domain.

Cache layout:
    <output_dir>/.cache/empresas/<domain>/
        company_results.json
        empresa_osint.txt
        empresa_analysis.txt
"""

import json
import shutil
from pathlib import Path
from typing import Any, Dict, Optional


def _cache_dir(output_dir: Path, domain: str) -> Path:
    """Return the cache directory for a normalized domain."""
    normalized = domain.lower().strip().replace("https://", "").replace("http://", "").strip("/")
    return output_dir / ".cache" / "empresas" / normalized


def has_company_cache(output_dir: Path, domain: str) -> bool:
    """Check if all company-level artifacts are cached for this domain."""
    base = _cache_dir(output_dir, domain)
    required = [
        base / "company_results.json",
        base / "empresa_osint.txt",
        base / "empresa_analysis.txt",
    ]
    return all(p.exists() for p in required)


def get_company_cache(output_dir: Path, domain: str) -> Optional[Dict[str, Any]]:
    """Load cached company artifacts if complete."""
    base = _cache_dir(output_dir, domain)
    company_results_path = base / "company_results.json"
    empresa_osint_path = base / "empresa_osint.txt"
    empresa_analysis_path = base / "empresa_analysis.txt"

    if not all(p.exists() for p in (company_results_path, empresa_osint_path, empresa_analysis_path)):
        return None

    company_results = json.loads(company_results_path.read_text(encoding="utf-8"))
    return {
        "company_results": company_results,
        "empresa_osint_path": empresa_osint_path,
        "empresa_analysis": empresa_analysis_path.read_text(encoding="utf-8"),
    }


def save_company_results(output_dir: Path, domain: str, company_results: Dict[str, Any]) -> None:
    """Cache Phase 4 company results."""
    base = _cache_dir(output_dir, domain)
    base.mkdir(parents=True, exist_ok=True)
    path = base / "company_results.json"
    path.write_text(json.dumps(company_results, indent=2, ensure_ascii=False), encoding="utf-8")


def save_empresa_osint(output_dir: Path, domain: str, empresa_osint_path: Path) -> Path:
    """Cache Phase 5 empresa OSINT text and return the cached path."""
    base = _cache_dir(output_dir, domain)
    base.mkdir(parents=True, exist_ok=True)
    cached_path = base / "empresa_osint.txt"
    shutil.copy2(empresa_osint_path, cached_path)
    return cached_path


def save_empresa_analysis(output_dir: Path, domain: str, empresa_analysis: str) -> None:
    """Cache Phase 7 empresa analysis text."""
    base = _cache_dir(output_dir, domain)
    base.mkdir(parents=True, exist_ok=True)
    path = base / "empresa_analysis.txt"
    path.write_text(empresa_analysis, encoding="utf-8")
