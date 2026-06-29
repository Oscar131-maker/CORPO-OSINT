"""
config.py — Centralized configuration for the OSINT Orchestrator.
"""

from pathlib import Path

# ─────────────────────────────────────────────────────────────────────────────
# PATHS
# ─────────────────────────────────────────────────────────────────────────────

PROJECT_ROOT = Path(__file__).resolve().parent
HELPERS_DIR = PROJECT_ROOT / "helpers"

# ─────────────────────────────────────────────────────────────────────────────
# OPENROUTER (legacy — no longer used by default)
# ─────────────────────────────────────────────────────────────────────────────

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MODEL = "anthropic/claude-sonnet-4"

# ─────────────────────────────────────────────────────────────────────────────
# GEMINI MODELS
# ─────────────────────────────────────────────────────────────────────────────

# Phase 3 — Domain discovery (fast, url_context tool enabled)
GEMINI_MODEL_DOMAIN = "gemini-3.1-flash-lite"

# Phase 4 — Company profiler (thinking=MINIMAL)
GEMINI_MODEL_PROFILER = "gemini-3.1-flash-lite"

# Phases 5/6/6b/7 — Map-reduce analysis (thinking=MINIMAL)
# Switched to gemini-3.1-flash-lite to keep bulk pricing sustainable.
GEMINI_MODEL_ANALYSIS = "gemini-3.1-flash-lite"

# ─────────────────────────────────────────────────────────────────────────────
# PROMPTS DIRECTORY
# ─────────────────────────────────────────────────────────────────────────────

PROMPTS_DIR = PROJECT_ROOT / "prompts"

# ─────────────────────────────────────────────────────────────────────────────
# LINKEDIN DEFAULTS
# ─────────────────────────────────────────────────────────────────────────────

# Default limits are tuned for bulk/cost-optimized runs.
# These are the standard settings; increase only when quality outweighs cost.
DEFAULT_POSTS_LIMIT = 25
DEFAULT_COMMENTS_LIMIT = 30

# ─────────────────────────────────────────────────────────────────────────────
# DORKS DEFAULTS
# ─────────────────────────────────────────────────────────────────────────────

DEFAULT_NUM_RESULTS = 5
DEFAULT_SCRAPE_CONCURRENCY = 5

# ─────────────────────────────────────────────────────────────────────────────
# BULK / COST OPTIMIZATION
# ─────────────────────────────────────────────────────────────────────────────

# Smaller map-reduce chunks reduce REDUCE input size and overall cost,
# at the expense of more parallel MAP calls.
MAX_CHUNK_CHARS = 80_000
MAP_CONCURRENCY = 5

# ─────────────────────────────────────────────────────────────────────────────
# OUTPUT
# ─────────────────────────────────────────────────────────────────────────────

DEFAULT_OUTPUT_DIR = Path(".")
