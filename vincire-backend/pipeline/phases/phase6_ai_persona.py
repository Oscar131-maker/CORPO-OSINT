"""
phase6_ai_persona.py — AI analysis of persona OSINT results via Gemini.
"""

from pathlib import Path

from config import GEMINI_MODEL_ANALYSIS
from utils.gemini_client import load_prompt
from utils.gemini_map_reduce import gemini_map_reduce_analysis
from utils.logger import OrchestrationLogger
from utils.text_cleaner import preclean_osint_text


async def analyze_persona(
    persona_path: Path,
    gemini_key: str,
    logger: OrchestrationLogger,
    model: str = GEMINI_MODEL_ANALYSIS,
) -> str:
    """
    Read persona OSINT results and run Gemini map-reduce analysis.

    Returns:
        Analysis text string.
    """
    log = logger.log

    if not persona_path or not persona_path.exists():
        return "[Archivo de persona OSINT no disponible]"

    raw_text = persona_path.read_text(encoding="utf-8")

    if len(raw_text.strip()) < 200:
        log.warning("Persona OSINT data too short for analysis")
        return "[Datos insuficientes para análisis de persona]"

    persona_text = preclean_osint_text(raw_text)
    log.info(f"Pre-cleaned persona text: {len(raw_text):,} → {len(persona_text):,} chars "
             f"({(1 - len(persona_text)/len(raw_text))*100:.0f}% reduction)")

    prompt_template = load_prompt("phase_6_ai_analysis_persona.txt")

    return await gemini_map_reduce_analysis(
        text=persona_text,
        prompt_template=prompt_template,
        api_key=gemini_key,
        label="PERSONA",
        logger=logger,
        model=model,
    )
