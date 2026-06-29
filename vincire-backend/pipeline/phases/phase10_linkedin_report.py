"""
phase10_linkedin_report.py — LinkedIn-first social-selling report generation.

Produces a concise, personality-driven intelligence report from the
already-collected structured data. It does NOT read the full REPORTE_OSINT
final report; instead it uses compact inputs:
    - profile_data (dict)
    - posts_items / comments_items (raw LinkedIn JSON, limited to top N)
    - empresa_path (raw OSINT text, truncated)
    - company_results / tech_spy (structured data)

This keeps token cost minimal compared to re-analyzing the full OSINT report.
The output is optimized for writing a highly personalized first LinkedIn message.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import GEMINI_MODEL_DOMAIN
from utils.gemini_client import gemini_call, load_prompt
from utils.logger import OrchestrationLogger

# Compact inputs to control token cost
MAX_POSTS = 25
MAX_COMMENTS = 50
MAX_EMPRESA_CHARS = 8_000


def _compact_profile(profile_data: Dict[str, Any]) -> str:
    """Build a compact text summary from mapped profile data."""
    lines = [
        f"Nombre: {profile_data.get('fullname', 'N/A')}",
        f"Headline: {profile_data.get('headline', 'N/A')}",
        f"Ubicación: {profile_data.get('location', {}).get('full', 'N/A')}",
        f"Empresa actual: {profile_data.get('company', 'N/A')}",
        f"Cargo actual: {profile_data.get('title', 'N/A')}",
    ]

    experience = profile_data.get("experience", [])[:5]
    if experience:
        lines.append("Experiencia reciente:")
        for exp in experience:
            lines.append(
                f"  - {exp.get('title', 'N/A')} en {exp.get('company', 'N/A')} "
                f"({exp.get('duration', 'N/A')})"
            )

    education = profile_data.get("education", [])[:3]
    if education:
        lines.append("Educación:")
        for edu in education:
            lines.append(f"  - {edu.get('school', 'N/A')}: {edu.get('degree', 'N/A')}")

    about = profile_data.get("about", "").strip()
    if about:
        lines.append(f"About:\n{about[:1_200]}")

    return "\n".join(lines)


def _compact_posts(posts_items: List[Dict[str, Any]]) -> str:
    """Convert raw posts to a compact, limited text block."""
    if not posts_items:
        return "No hay posts disponibles."

    blocks = []
    for i, post in enumerate(posts_items[:MAX_POSTS], 1):
        text = post.get("text", "").strip()
        if not text:
            continue
        date = post.get("posted_at", {}).get("date", "N/A")
        stats = post.get("stats", {})
        blocks.append(
            f"POST #{i} ({date})\n"
            f"{text[:800]}{'...' if len(text) > 800 else ''}\n"
            f"[Reacciones: {stats.get('total_reactions', 0)} | "
            f"Comentarios: {stats.get('comments', 0)} | Reposts: {stats.get('reposts', 0)}]"
        )
    return "\n\n".join(blocks)


def _compact_comments(comments_items: List[Dict[str, Any]]) -> str:
    """Convert raw comments to a compact, limited text block."""
    if not comments_items:
        return "No hay comentarios disponibles."

    blocks = []
    for i, comment in enumerate(comments_items[:MAX_COMMENTS], 1):
        text = comment.get("comment_text", "").strip()
        if not text:
            continue
        date = comment.get("created_at", {}).get("formatted", "N/A")
        post_info = comment.get("post", {})
        post_text = post_info.get("post_text", "").strip()
        post_ctx = post_text[:200] + "..." if len(post_text) > 200 else post_text

        blocks.append(
            f"COMENTARIO #{i} ({date})\n"
            f"[Post original: {post_ctx}]\n"
            f"{text[:600]}{'...' if len(text) > 600 else ''}"
        )
    return "\n\n".join(blocks)


def _compact_empresa(empresa_path: Optional[Path]) -> str:
    """Read and truncate empresa raw OSINT text."""
    if not empresa_path or not empresa_path.exists():
        return "No hay datos OSINT de empresa."
    text = empresa_path.read_text(encoding="utf-8")
    if len(text) > MAX_EMPRESA_CHARS:
        text = text[:MAX_EMPRESA_CHARS] + "\n... [truncado para eficiencia]"
    return text


def _compact_company_intel(company_results: Dict[str, Any], tech_spy: List[Dict[str, Any]]) -> str:
    """Compact company intelligence and tech stack."""
    lines = []
    profile = company_results.get("company_profile", "")
    if profile and profile != "[Error]":
        lines.append(f"Perfil de empresa (web):\n{profile[:2_000]}")

    sitemap = company_results.get("sitemap_report", {})
    if sitemap and not sitemap.get("error"):
        lines.append(f"Sitemap: {sitemap}")

    if tech_spy:
        lines.append("Tecnologías detectadas:")
        for item in tech_spy[:5]:
            url = item.get("url", item.get("final_url", "N/A"))
            techs = ", ".join(item.get("technologies", [])[:10]) or "Ninguna"
            lines.append(f"  - {url}: {techs}")

    return "\n".join(lines) or "No hay inteligencia de empresa adicional."


def _build_linkedin_data_block(
    profile_data: Dict[str, Any],
    posts_items: List[Dict[str, Any]],
    comments_items: List[Dict[str, Any]],
    empresa_path: Optional[Path],
    company_results: Dict[str, Any],
) -> str:
    """Assemble the compact data block for the LinkedIn prompt."""
    return f"""PERFIL LINKEDIN:
{_compact_profile(profile_data)}

POSTS RECIENTES (top {MAX_POSTS}):
{_compact_posts(posts_items)}

COMENTARIOS RECIENTES (top {MAX_COMMENTS}):
{_compact_comments(comments_items)}

DATOS OSINT EMPRESA:
{_compact_empresa(empresa_path)}

INTELIGENCIA EMPRESA Y TECH STACK:
{_compact_company_intel(company_results, company_results.get('tech_spy', []))}
"""


async def generate_linkedin_report(
    profile_data: Dict[str, Any],
    posts_items: List[Dict[str, Any]],
    comments_items: List[Dict[str, Any]],
    empresa_path: Optional[Path],
    company_results: Dict[str, Any],
    output_dir: Path,
    timestamp: str,
    gemini_key: str,
    logger: OrchestrationLogger,
) -> Path:
    """
    Generate a LinkedIn-first social-selling report and save it to disk.

    Returns:
        Path to the generated REPORTE_LINKEDIN_*.txt file.
    """
    log = logger.log

    data_block = _build_linkedin_data_block(
        profile_data=profile_data,
        posts_items=posts_items,
        comments_items=comments_items,
        empresa_path=empresa_path,
        company_results=company_results,
    )

    log.info(f"[LINKEDIN REPORT] Compact data block: {len(data_block):,} chars")

    prompt_template = load_prompt("phase_10_linkedin_report.txt")
    prompt = prompt_template.format(data=data_block)

    log.info(f"[LINKEDIN REPORT] Calling Gemini ({GEMINI_MODEL_DOMAIN}, thinking=MINIMAL) ...")
    response = await gemini_call(
        prompt=prompt,
        api_key=gemini_key,
        model=GEMINI_MODEL_DOMAIN,
        thinking_level="MINIMAL",
        phase_label="Phase 10",
    )

    report_path = output_dir / f"REPORTE_LINKEDIN_{profile_data.get('fullname', 'prospect').replace(' ', '_')}_{timestamp}.txt"
    report_path.write_text(response, encoding="utf-8")

    log.info(f"[LINKEDIN REPORT] Saved: {report_path} ({len(response):,} chars)")
    return report_path
