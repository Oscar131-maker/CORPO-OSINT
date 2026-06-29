"""
phase8_report.py — Final comprehensive .txt report generation.
"""

from pathlib import Path
from typing import Any, Dict, List

from osint_dorks import _safe
from utils.logger import OrchestrationLogger


def generate_report(
    profile_data: Dict[str, Any],
    domain: str,
    company_results: Dict[str, Any],
    persona_analysis: str,
    empresa_analysis: str,
    posts_analysis: str,
    comments_analysis: str,
    output_dir: Path,
    timestamp: str,
    logger: OrchestrationLogger,
) -> Path:
    """
    Generate the final comprehensive .txt report with all pipeline outputs.

    Returns:
        Path to the generated report file.
    """
    log = logger.log
    lines: List[str] = []

    def section(title: str):
        lines.append("")
        lines.append("=" * 60)
        lines.append(f"  {title}")
        lines.append("=" * 60)

    # ══════════════════════════════════════════════════════════════════════════
    # 1. DETALLES DEL PERFIL DE LINKEDIN
    # ══════════════════════════════════════════════════════════════════════════
    section("1. Detalles del perfil de LinkedIn")
    lines.append(f"Nombre completo: {profile_data.get('fullname', 'N/A')}")
    lines.append(f"Nombre: {profile_data.get('first_name', 'N/A')}")
    lines.append(f"Apellido: {profile_data.get('last_name', 'N/A')}")
    lines.append(f"Headline LinkedIn: {profile_data.get('headline', 'N/A')}")
    lines.append(f"Username: {profile_data.get('public_identifier', 'N/A')}")
    lines.append(f"Fotografía: {profile_data.get('profile_picture_url', 'N/A')}")
    lines.append(f"Acerca de (LinkedIn): {profile_data.get('about', 'N/A')}")

    loc = profile_data.get("location", {})
    if isinstance(loc, dict):
        lines.append(f"Ubicación (país): {loc.get('country', 'N/A')}")
        lines.append(f"Ubicación (ciudad): {loc.get('city', 'N/A')}")
    else:
        lines.append(f"Ubicación: {loc}")

    # ── Experience ───────────────────────────────────────────────────────────
    lines.append("")
    lines.append("── Experiencia ──")
    for exp in profile_data.get("experience", []):
        lines.append("")
        lines.append(f"  Cargo: {exp.get('title', 'N/A')}")
        lines.append(f"  Empresa: {exp.get('company', 'N/A')}")
        lines.append(f"  Ubicación empresa: {exp.get('location', 'N/A')}")
        lines.append(f"  Descripción: {exp.get('description', 'N/A')}")
        lines.append(f"  Duración: {exp.get('duration', 'N/A')}")
        lines.append("  ----")

    # ── Education ────────────────────────────────────────────────────────────
    lines.append("")
    lines.append("── Educación ──")
    for edu in profile_data.get("education", []):
        lines.append("")
        lines.append(f"  Universidad: {edu.get('school', 'N/A')}")
        lines.append(f"  Grado: {edu.get('degree', 'N/A')}")
        lines.append(f"  Duración: {edu.get('duration', 'N/A')}")
        lines.append("  ----")

    # ── Projects ─────────────────────────────────────────────────────────────
    lines.append("")
    lines.append("── Proyectos ──")
    for proj in profile_data.get("projects", []):
        lines.append("")
        lines.append(f"  Nombre: {proj.get('name', 'N/A')}")
        lines.append(f"  Descripción: {proj.get('description', 'N/A')}")
        lines.append(f"  Asociación: {proj.get('associated_with', 'N/A')}")
        lines.append("  ----")

    # ── Certifications ───────────────────────────────────────────────────────
    lines.append("")
    lines.append("── Certificaciones ──")
    for cert in profile_data.get("certifications", []):
        lines.append("")
        lines.append(f"  Nombre: {cert.get('name', 'N/A')}")
        lines.append(f"  Emisor: {cert.get('issuer', 'N/A')}")
        lines.append("  ----")

    # ── Languages ────────────────────────────────────────────────────────────
    lines.append("")
    lines.append("── Idiomas ──")
    for lang in profile_data.get("languages", []):
        lines.append("")
        lines.append(f"  Idioma: {lang.get('language', 'N/A')}")
        lines.append(f"  Proficiency: {lang.get('proficiency', 'N/A')}")
        lines.append("  ----")

    # ══════════════════════════════════════════════════════════════════════════
    # 2. ANÁLISIS PSICOLÓGICO Y ANTROPOLÓGICO — POSTS
    # ══════════════════════════════════════════════════════════════════════════
    section("2. Análisis psicológico y antropológico (Posts de LinkedIn)")
    lines.append("")
    lines.append(posts_analysis if posts_analysis else "[Sin resultados de análisis de posts]")

    # ══════════════════════════════════════════════════════════════════════════
    # 3. ANÁLISIS PSICOLÓGICO Y ANTROPOLÓGICO — COMENTARIOS
    # ══════════════════════════════════════════════════════════════════════════
    section("3. Análisis psicológico y antropológico (Comentarios de LinkedIn)")
    lines.append("")
    lines.append(comments_analysis if comments_analysis else "[Sin resultados de análisis de comentarios]")

    # ══════════════════════════════════════════════════════════════════════════
    # 4. RESULTADOS OSINT — PERSONA
    # ══════════════════════════════════════════════════════════════════════════
    section("4. Resultados OSINT sobre la persona")
    lines.append("")
    lines.append(persona_analysis if persona_analysis else "[Sin resultados de análisis OSINT persona]")

    # ══════════════════════════════════════════════════════════════════════════
    # 5. PERFIL DE EMPRESA A PARTIR DE SU SITIO WEB
    # ══════════════════════════════════════════════════════════════════════════
    section("5. Perfil de empresa a partir de su sitio web")
    lines.append(f"Dominio: {domain}")
    lines.append("")

    # Company profile
    lines.append("── Productos y servicios ──")
    lines.append(company_results.get("company_profile", "[No disponible]"))
    lines.append("")

    # Sitemap
    lines.append("── Número de páginas y distribución ──")
    sitemap = company_results.get("sitemap_report", {})
    if isinstance(sitemap, dict) and "error" not in sitemap:
        lines.append(f"  Total URLs: {sitemap.get('total_urls', 0):,}")
        desglose = sitemap.get("desglose", {})
        if desglose:
            lines.append("  Desglose:")
            total = sitemap.get("total_urls", 1) or 1
            for cat, count in desglose.items():
                pct = count / total * 100
                lines.append(f"    {cat:<22} {count:>8,}   ({pct:.1f}%)")
    else:
        lines.append(f"  {sitemap}")
    lines.append("")

    # Technologies
    lines.append("── Tecnologías ──")
    tech_data = company_results.get("tech_spy", [])
    if tech_data and isinstance(tech_data, list):
        for entry in tech_data:
            if isinstance(entry, dict):
                techs = entry.get("technologies", [])
                cats = entry.get("categories", [])
                lines.append(f"  URL: {entry.get('url', 'N/A')}")
                lines.append(f"  Tecnologías: {', '.join(techs) if techs else 'Ninguna detectada'}")
                lines.append(f"  Categorías: {', '.join(cats) if cats else 'N/A'}")
    else:
        lines.append("  [No disponible]")

    # ══════════════════════════════════════════════════════════════════════════
    # 6. RESULTADOS OSINT — EMPRESA
    # ══════════════════════════════════════════════════════════════════════════
    section("6. Resultados OSINT sobre la empresa")
    lines.append("")
    lines.append(empresa_analysis if empresa_analysis else "[Sin resultados de análisis OSINT empresa]")

    # ── Write report ─────────────────────────────────────────────────────────
    safe_name = _safe(profile_data.get("fullname", "unknown"))
    report_path = output_dir / f"REPORTE_OSINT_{safe_name}_{timestamp}.txt"
    report_content = "\n".join(lines)
    report_path.write_text(report_content, encoding="utf-8")
    log.info(f"Final report saved → {report_path} ({len(report_content):,} chars)")

    return report_path
