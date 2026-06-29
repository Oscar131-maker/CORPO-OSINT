"""
openrouter.py — OpenRouter API client with map-reduce support.

Provides:
    - Single-call API requests
    - Map-reduce pattern for large text analysis (parallel MAP)
"""

import asyncio
from typing import List, Tuple

import httpx

from config import OPENROUTER_API_URL, OPENROUTER_MODEL, MAX_CHUNK_CHARS, MAP_CONCURRENCY
from utils.logger import OrchestrationLogger

_MAX_RETRIES = 2
_RETRY_DELAY = 5  # seconds


def _split_oversized(text: str, max_chars: int) -> List[str]:
    """Split a single block that exceeds max_chars by line or hard boundary."""
    parts = []
    lines = text.split("\n")
    current = ""
    for line in lines:
        if len(current) + len(line) + 1 > max_chars:
            if current:
                parts.append(current)
            if len(line) > max_chars:
                for start in range(0, len(line), max_chars):
                    parts.append(line[start:start + max_chars])
                current = ""
            else:
                current = line
        else:
            current = current + "\n" + line if current else line
    if current:
        parts.append(current)
    return parts


def _chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> List[str]:
    """Split text into chunks respecting paragraph boundaries."""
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


async def openrouter_call(
    prompt: str,
    api_key: str,
    max_tokens: int = 8000,
    temperature: float = 0.3,
    model: str = OPENROUTER_MODEL,
) -> str:
    """Make a single call to OpenRouter API with retry on transient errors."""
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(
                    OPENROUTER_API_URL,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": max_tokens,
                        "temperature": temperature,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
        except (httpx.HTTPStatusError, httpx.TimeoutException) as exc:
            if attempt < _MAX_RETRIES:
                await asyncio.sleep(_RETRY_DELAY * attempt)
                continue
            raise exc


async def _map_one_chunk(
    index: int,
    chunk: str,
    total: int,
    label: str,
    api_key: str,
    log,
    semaphore: asyncio.Semaphore,
) -> Tuple[int, str]:
    """Process a single MAP chunk with concurrency control."""
    async with semaphore:
        log.info(f"[{label}] MAP chunk {index}/{total} ({len(chunk):,} chars)...")
        map_prompt = (
            "Analiza el siguiente fragmento de datos OSINT y extrae TODOS los datos "
            "relevantes, citas textuales, URLs, nombres, y deducciones posibles. "
            "Sé exhaustivo y no omitas nada importante.\n\n"
            f"Fragmento {index}/{total}:\n{chunk}\n\n"
            "Proporciona un resumen analítico detallado de este fragmento:"
        )
        summary = await openrouter_call(map_prompt, api_key, max_tokens=4000)
        log.info(f"[{label}] MAP chunk {index} done ({len(summary):,} chars)")
        return index, summary


async def map_reduce_analysis(
    text: str,
    prompt_template: str,
    api_key: str,
    label: str,
    logger: OrchestrationLogger,
) -> str:
    """
    Map-reduce pattern for large text analysis.
    - If text fits in one call → single pass
    - If too large → parallel MAP each chunk, then reduce summaries
    """
    log = logger.log
    chunks = _chunk_text(text)

    if len(chunks) == 1:
        log.info(f"[{label}] Single-pass analysis ({len(text):,} chars)")
        full_prompt = prompt_template.format(data=text)
        return await openrouter_call(full_prompt, api_key)

    # MAP phase: parallel summarization
    log.info(f"[{label}] Map-Reduce: {len(chunks)} chunks (concurrency={MAP_CONCURRENCY})")
    semaphore = asyncio.Semaphore(MAP_CONCURRENCY)
    tasks = [
        _map_one_chunk(i, chunk, len(chunks), label, api_key, log, semaphore)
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

    # REDUCE phase: final synthesis
    combined_summaries = "\n\n".join(summaries)
    log.info(f"[{label}] REDUCE phase ({len(combined_summaries):,} chars from {len(summaries)} summaries)...")

    reduce_prompt = prompt_template.format(data=combined_summaries)
    result = await openrouter_call(reduce_prompt, api_key, max_tokens=8000)
    log.info(f"[{label}] Analysis complete ({len(result):,} chars)")

    return result
