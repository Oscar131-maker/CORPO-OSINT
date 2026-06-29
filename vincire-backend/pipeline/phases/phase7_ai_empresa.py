"""
phase7_ai_empresa.py — AI analysis of empresa OSINT results via Gemini.
"""

from pathlib import Path

from config import GEMINI_MODEL_ANALYSIS
from utils.gemini_client import load_prompt
from utils.gemini_map_reduce import gemini_map_reduce_analysis
from utils.logger import OrchestrationLogger
from utils.text_cleaner import preclean_osint_text


async def analyze_empresa(
    empresa_path: Path,
    gemini_key: str,
    logger: OrchestrationLogger,
    model: str = GEMINI_MODEL_ANALYSIS,
) -> str:
    """
    Read empresa OSINT results and run Gemini map-reduce analysis.

    Returns:
        Analysis text string.
    """
    log = logger.log

    if not empresa_path or not empresa_path.exists():
        return "[Archivo de empresa OSINT no disponible]"

    raw_text = empresa_path.read_text(encoding="utf-8")

    if len(raw_text.strip()) < 200:
        log.warning("Empresa OSINT data too short for analysis")
        return "[Datos insuficientes para análisis de empresa]"

    empresa_text = preclean_osint_text(raw_text)
    log.info(f"Pre-cleaned empresa text: {len(raw_text):,} → {len(empresa_text):,} chars "
             f"({(1 - len(empresa_text)/len(raw_text))*100:.0f}% reduction)")

    prompt_template = load_prompt("phase_7_ai_analysis_empresa.txt")

    return await gemini_map_reduce_analysis(
        text=empresa_text,
        prompt_template=prompt_template,
        api_key=gemini_key,
        label="EMPRESA",
        logger=logger,
        model=model,
    )
