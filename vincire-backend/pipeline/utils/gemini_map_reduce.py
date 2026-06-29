"""
gemini_map_reduce.py — Map-reduce analysis using Gemini models.

Provides:
    - gemini_map_reduce_analysis() : same interface as openrouter.map_reduce_analysis()
      but uses Gemini gemini-3.1-flash-lite with thinking_level=MINIMAL.

MAP phase runs sequentially (Gemini SDK is sync/blocking per call, wrapped in
run_in_executor). REDUCE phase is a single final call.
"""

import asyncio
from typing import List, Tuple

from config import GEMINI_MODEL_ANALYSIS, MAX_CHUNK_CHARS, MAP_CONCURRENCY
from utils.gemini_client import gemini_call, load_prompt
from utils.logger import OrchestrationLogger


def _split_oversized(text: str, max_chars: int) -> List[str]:
    parts = []
    lines = text.split("\n")
    current = ""
    for line in lines:
        if len(current) + len(line) + 1 > max_chars:
            if current:
                parts.append(current)
            if len(line) > max_chars:
                for start in range(0, len(line), max_chars):
                    parts.append(line[start : start + max_chars])
                current = ""
            else:
                current = line
        else:
            current = current + "\n" + line if current else line
    if current:
        parts.append(current)
    return parts


def _chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> List[str]:
    if len(text) <= max_chars:
        return [text]
    chunks: List[str] = []
    current = ""
    paragraphs = text.split("\n\n")
    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_oversized(para, max_chars))
            continue
        if len(current) + len(para) + 2 > max_chars:
            if current:
                chunks.append(current)
            current = para
        else:
            current = current + "\n\n" + para if current else para
    if current:
        chunks.append(current)
    return chunks


async def _map_one_chunk(
    index: int,
    chunk: str,
    total: int,
    label: str,
    api_key: str,
    log,
    semaphore: asyncio.Semaphore,
    map_prompt_template: str,
    model: str,
) -> Tuple[int, str]:
    """Process a single MAP chunk with concurrency control."""
    async with semaphore:
        log.info(f"[{label}] MAP chunk {index}/{total} ({len(chunk):,} chars)...")
        map_prompt = map_prompt_template.format(i=index, total=total, chunk=chunk)
        summary = await gemini_call(
            prompt=map_prompt,
            api_key=api_key,
            model=model,
            thinking_level="MINIMAL",
            phase_label=f"Phase 6 ({label}) MAP",
        )
        log.info(f"[{label}] MAP chunk {index} done ({len(summary):,} chars)")
        return index, summary


async def gemini_map_reduce_analysis(
    text: str,
    prompt_template: str,
    api_key: str,
    label: str,
    logger: OrchestrationLogger,
    model: str = GEMINI_MODEL_ANALYSIS,
) -> str:
    """
    Map-reduce pattern using Gemini.

    - Single pass if text fits in one chunk.
    - MAP (parallel, thinking=LOW) + REDUCE (thinking=MEDIUM) if too large.
    """
    log = logger.log
    chunks = _chunk_text(text)

    if len(chunks) == 1:
        log.info(f"[{label}] Single-pass Gemini analysis ({len(text):,} chars)")
        full_prompt = prompt_template.format(data=text)
        return await gemini_call(
            prompt=full_prompt,
            api_key=api_key,
            model=model,
            thinking_level="MINIMAL",
            phase_label=f"Phase 6 ({label})",
        )

    # MAP phase
    log.info(f"[{label}] Gemini Map-Reduce: {len(chunks)} chunks (concurrency={MAP_CONCURRENCY})")

    # Load the MAP chunk prompt from /prompts
    try:
        map_prompt_template = load_prompt("phase_5_map_reduce.txt")
    except FileNotFoundError:
        map_prompt_template = (
            "Analiza el siguiente fragmento de datos OSINT y extrae TODOS los datos "
            "relevantes, citas textuales, URLs, nombres, y deducciones posibles. "
            "Sé exhaustivo y no omitas nada importante.\n\n"
            "Fragmento {i}/{total}:\n{chunk de texto OSINT}\n\n"
            "Proporciona un resumen analítico detallado de este fragmento:"
        )

    semaphore = asyncio.Semaphore(MAP_CONCURRENCY)
    tasks = [
        _map_one_chunk(i, chunk, len(chunks), label, api_key, log, semaphore, map_prompt_template, model)
        for i, chunk in enumerate(chunks, 1)
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    summaries = []
    for r in sorted(results, key=lambda x: x[0] if isinstance(x, tuple) else 999):
        if isinstance(r, Exception):
            log.warning(f"[{label}] MAP chunk failed: {r}")
            continue
        idx, summary = r
        summaries.append(f"--- Resumen fragmento {idx} ---\n{summary}")

    if not summaries:
        return "[Error: all MAP chunks failed]"

    # REDUCE phase
    combined_summaries = "\n\n".join(summaries)
    log.info(
        f"[{label}] REDUCE phase ({len(combined_summaries):,} chars from {len(summaries)} summaries)..."
    )
    reduce_prompt = prompt_template.format(data=combined_summaries)
    result = await gemini_call(
        prompt=reduce_prompt,
        api_key=api_key,
        model=model,
        thinking_level="MINIMAL",
        phase_label=f"Phase 6 ({label}) REDUCE",
    )
    log.info(f"[{label}] Analysis complete ({len(result):,} chars)")
    return result
