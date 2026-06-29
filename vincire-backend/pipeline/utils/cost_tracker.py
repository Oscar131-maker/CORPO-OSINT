"""
cost_tracker.py — Token-cost estimation and reporting for Gemini + SerperDev.

Tracks:
    - Every Gemini call (model, input/output chars, thinking level, url_context).
    - Every SerperDev search query.

Produces a plain-text cost report at the end of the orchestrator pipeline.

NOTE: Token counts are ESTIMATES. Gemini does not return usage metadata in the
streaming SDK path used here, so we approximate 1 token ≈ 4 characters for
Spanish/English mixed text. Actual Gemini billing may differ slightly.
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# ─────────────────────────────────────────────────────────────────────────────
# PRICING (USD per 1,000,000 tokens) — update as needed
# ─────────────────────────────────────────────────────────────────────────────

GEMINI_PRICING: Dict[str, Dict[str, float]] = {
    "gemini-3.1-flash-lite": {"input": 0.25, "output": 1.50},
    "gemini-3.5-flash": {"input": 1.50, "output": 9.00},
    "gemini-3.1-flash": {"input": 0.50, "output": 3.00},
    "gemini-3.1-pro-preview": {"input": 2.00, "output": 12.00},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
}

SERPER_COST_PER_QUERY_USD = 0.001

# Heuristic: 1 token ≈ 4 chars for Spanish/English mixed text.
CHARS_PER_TOKEN = 4


@dataclass
class GeminiCall:
    phase: str
    model: str
    input_chars: int
    output_chars: int
    thinking_level: str
    use_url_context: bool

    @property
    def input_tokens(self) -> int:
        return max(1, self.input_chars // CHARS_PER_TOKEN) if self.input_chars else 0

    @property
    def output_tokens(self) -> int:
        return max(1, self.output_chars // CHARS_PER_TOKEN) if self.output_chars else 0

    @property
    def input_cost(self) -> float:
        price = GEMINI_PRICING.get(self.model, {}).get("input", 1.50)
        return self.input_tokens * price / 1_000_000

    @property
    def output_cost(self) -> float:
        price = GEMINI_PRICING.get(self.model, {}).get("output", 9.00)
        return self.output_tokens * price / 1_000_000

    @property
    def total_cost(self) -> float:
        return self.input_cost + self.output_cost


@dataclass
class SerperQuery:
    phase: str
    query: str
    cost: float = SERPER_COST_PER_QUERY_USD


class CostTracker:
    """Collects API usage and renders a human-readable cost report."""

    def __init__(self):
        self.gemini_calls: List[GeminiCall] = []
        self.serper_queries: List[SerperQuery] = []

    def add_gemini_call(
        self,
        phase: str,
        model: str,
        input_text: str,
        output_text: str,
        thinking_level: str = "MEDIUM",
        use_url_context: bool = False,
    ) -> None:
        self.gemini_calls.append(
            GeminiCall(
                phase=phase,
                model=model,
                input_chars=len(input_text),
                output_chars=len(output_text),
                thinking_level=thinking_level,
                use_url_context=use_url_context,
            )
        )

    def add_serper_query(self, phase: str, query: str) -> None:
        self.serper_queries.append(SerperQuery(phase=phase, query=query))

    def phase_summary(self) -> Dict[str, Dict[str, float]]:
        """Aggregate costs by phase label."""
        summary: Dict[str, Dict[str, float]] = {}

        for call in self.gemini_calls:
            entry = summary.setdefault(call.phase, {"gemini_input_tokens": 0, "gemini_output_tokens": 0, "gemini_cost": 0.0, "serper_queries": 0, "serper_cost": 0.0})
            entry["gemini_input_tokens"] += call.input_tokens
            entry["gemini_output_tokens"] += call.output_tokens
            entry["gemini_cost"] += call.total_cost

        for q in self.serper_queries:
            entry = summary.setdefault(q.phase, {"gemini_input_tokens": 0, "gemini_output_tokens": 0, "gemini_cost": 0.0, "serper_queries": 0, "serper_cost": 0.0})
            entry["serper_queries"] += 1
            entry["serper_cost"] += q.cost

        return summary

    def generate_report(
        self,
        output_dir: Path,
        timestamp: str,
        profile_name: str = "prospect",
    ) -> Path:
        """Write a plain-text cost breakdown and return the file path."""
        summary = self.phase_summary()

        total_gemini_cost = sum(c.total_cost for c in self.gemini_calls)
        total_serper_cost = sum(q.cost for q in self.serper_queries)
        total_cost = total_gemini_cost + total_serper_cost
        total_gemini_input_tokens = sum(c.input_tokens for c in self.gemini_calls)
        total_gemini_output_tokens = sum(c.output_tokens for c in self.gemini_calls)
        total_serper_queries = len(self.serper_queries)

        lines = [
            "=" * 60,
            "  COSTOS ESTIMADOS DEL PIPELINE",
            "=" * 60,
            f"Generado: {datetime.now().isoformat()}",
            f"Prospecto: {profile_name}",
            f"Timestamp: {timestamp}",
            "",
            "NOTA IMPORTANTE:",
            "- Los tokens son ESTIMADOS (1 token ≈ 4 caracteres).",
            "- Gemini no expone metadatos de uso en respuestas streaming.",
            "- Apify NO está incluido en este desglose.",
            "- Precios reflejan la tarifa Paid Tier de Gemini API.",
            "",
            "─" * 60,
            "  DESGLOSE POR FASE",
            "─" * 60,
        ]

        for phase in sorted(summary.keys(), key=lambda x: _phase_sort_key(x)):
            data = summary[phase]
            phase_cost = data["gemini_cost"] + data["serper_cost"]
            lines.append(f"\n{phase}")
            lines.append(f"  Gemini input tokens:  {data['gemini_input_tokens']:,}")
            lines.append(f"  Gemini output tokens: {data['gemini_output_tokens']:,}")
            lines.append(f"  Gemini cost:          ${data['gemini_cost']:.4f}")
            lines.append(f"  Serper queries:       {data['serper_queries']:,}")
            lines.append(f"  Serper cost:          ${data['serper_cost']:.4f}")
            lines.append(f"  ── Subtotal:          ${phase_cost:.4f}")

        lines.extend([
            "",
            "─" * 60,
            "  RESUMEN GLOBAL",
            "─" * 60,
            f"Total Gemini input tokens:  {total_gemini_input_tokens:,}",
            f"Total Gemini output tokens: {total_gemini_output_tokens:,}",
            f"Total Gemini cost:          ${total_gemini_cost:.4f}",
            f"Total Serper queries:       {total_serper_queries:,}",
            f"Total Serper cost:          ${total_serper_cost:.4f}",
            f"TOTAL ESTIMADO:             ${total_cost:.4f}",
            "=" * 60,
        ])

        report_path = output_dir / f"COSTOS_PIPELINE_{profile_name.replace(' ', '_')}_{timestamp}.txt"
        report_path.write_text("\n".join(lines), encoding="utf-8")
        return report_path

    def total_cost(self) -> float:
        return sum(c.total_cost for c in self.gemini_calls) + sum(q.cost for q in self.serper_queries)


_global_tracker = CostTracker()


def get_tracker() -> CostTracker:
    """Return the global cost tracker instance."""
    return _global_tracker


def _phase_sort_key(label: str) -> int:
    """Sort phase labels like 'Phase 3', 'Phase 6b', 'Phase 10' numerically."""
    import re
    match = re.search(r"(\d+)(?:\.(\d+)|b?)", label)
    if not match:
        return 9999
    major = int(match.group(1))
    minor = int(match.group(2)) if match.group(2) else 0
    is_b = 1 if "b" in label.lower() else 0
    return major * 1000 + minor * 10 + is_b
