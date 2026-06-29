"""
phase6b_ai_linkedin_content.py — AI psychological/anthropological analysis of
LinkedIn posts and comments via Gemini.

Produces:
    - Section 2: Analysis from posts (interests, desires, communication intent)
    - Section 3: Analysis from comments (opinions, ideology, values, beliefs)
"""

from typing import Any, Dict, List

from config import GEMINI_MODEL_ANALYSIS
from utils.gemini_client import load_prompt
from utils.gemini_map_reduce import gemini_map_reduce_analysis
from utils.logger import OrchestrationLogger


# ─────────────────────────────────────────────────────────────────────────────
# FORMATTING HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _format_posts_for_analysis(posts_items: List[Dict[str, Any]]) -> str:
    """Convert raw posts JSON into readable text for AI analysis."""
    blocks = []
    for i, post in enumerate(posts_items, 1):
        text = post.get("text", "").strip()
        if not text:
            continue
        date = post.get("posted_at", {}).get("date", "N/A")
        stats = post.get("stats", {})
        reactions = stats.get("total_reactions", 0)
        comments = stats.get("comments", 0)
        reposts = stats.get("reposts", 0)

        block = (
            f"═══ POST #{i} ({date}) ═══\n"
            f"{text}\n"
            f"[Reacciones: {reactions} | Comentarios: {comments} | Reposts: {reposts}]\n"
        )
        blocks.append(block)
    return "\n".join(blocks)


def _format_comments_for_analysis(comments_items: List[Dict[str, Any]]) -> str:
    """Convert raw comments JSON into readable text for AI analysis."""
    blocks = []
    for i, comment in enumerate(comments_items, 1):
        text = comment.get("comment_text", "").strip()
        if not text:
            continue
        date = comment.get("created_at", {}).get("formatted", "N/A")

        # Include the post they were commenting on for context
        post_info = comment.get("post", {})
        post_text = post_info.get("post_text", "").strip()
        post_author = post_info.get("post_author", {}).get("name", "N/A")

        block = f"═══ COMENTARIO #{i} ({date}) ═══\n"
        if post_text:
            # Truncate long posts for context (first 300 chars)
            ctx = post_text[:300] + ("..." if len(post_text) > 300 else "")
            block += f"[En respuesta al post de {post_author}: \"{ctx}\"]\n"
        block += f"COMENTARIO: {text}\n"
        blocks.append(block)
    return "\n".join(blocks)


# ─────────────────────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────────────────────

async def analyze_posts(
    posts_items: List[Dict[str, Any]],
    gemini_key: str,
    logger: OrchestrationLogger,
    model: str = GEMINI_MODEL_ANALYSIS,
) -> str:
    """
    Analyze LinkedIn posts for psychological/anthropological insights.

    Returns:
        Analysis text (section 2 of the report).
    """
    log = logger.log

    if not posts_items:
        return "[No se encontraron posts de LinkedIn para analizar]"

    posts_text = _format_posts_for_analysis(posts_items)

    if len(posts_text.strip()) < 100:
        log.warning("Posts text too short for meaningful analysis")
        return "[Datos insuficientes en posts para análisis]"

    log.info(f"Formatted {len(posts_items)} posts → {len(posts_text):,} chars for AI analysis")

    prompt_template = load_prompt("phase_6_ai_analysis_post_linkedin.txt")

    return await gemini_map_reduce_analysis(
        text=posts_text,
        prompt_template=prompt_template,
        api_key=gemini_key,
        label="POSTS",
        logger=logger,
        model=model,
    )


async def analyze_comments(
    comments_items: List[Dict[str, Any]],
    gemini_key: str,
    logger: OrchestrationLogger,
    model: str = GEMINI_MODEL_ANALYSIS,
) -> str:
    """
    Analyze LinkedIn comments for opinions, ideology, values, beliefs.

    Returns:
        Analysis text (section 3 of the report).
    """
    log = logger.log

    if not comments_items:
        return "[No se encontraron comentarios de LinkedIn para analizar]"

    comments_text = _format_comments_for_analysis(comments_items)

    if len(comments_text.strip()) < 100:
        log.warning("Comments text too short for meaningful analysis")
        return "[Datos insuficientes en comentarios para análisis]"

    log.info(f"Formatted {len(comments_items)} comments → {len(comments_text):,} chars for AI analysis")

    prompt_template = load_prompt("phase_6b_ai_analysis_comments_linkedin.txt")

    return await gemini_map_reduce_analysis(
        text=comments_text,
        prompt_template=prompt_template,
        api_key=gemini_key,
        label="COMMENTS",
        logger=logger,
        model=model,
    )
