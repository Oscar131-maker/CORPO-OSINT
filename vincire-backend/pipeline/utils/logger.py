"""
logger.py — Centralized structured logging for the orchestrator.

Provides:
    - File log (DEBUG) → captures everything including tracebacks
    - Console log (INFO) → clean progress output
    - Metadata JSON → phase timings, success/failure audit trail
"""

import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict


class OrchestrationLogger:
    """Centralized logging with file + console + metadata tracking."""

    def __init__(self, output_dir: Path, timestamp: str):
        self.output_dir = output_dir
        self.timestamp = timestamp
        self.log_path = output_dir / f"orquestador_{timestamp}.log"
        self.metadata: Dict[str, Any] = {
            "start_time": datetime.now().isoformat(),
            "phases_completed": [],
            "phases_failed": [],
            "timings": {},
        }

        output_dir.mkdir(parents=True, exist_ok=True)

        # Configure root logger
        self.logger = logging.getLogger("orquestador")
        self.logger.setLevel(logging.DEBUG)
        self.logger.handlers.clear()

        # File handler (DEBUG level — captures everything)
        fh = logging.FileHandler(self.log_path, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)-8s] [%(name)s] %(message)s"
        ))
        self.logger.addHandler(fh)

        # Console handler (INFO level)
        ch = logging.StreamHandler(sys.stdout)
        ch.setLevel(logging.INFO)
        ch.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)-8s] %(message)s"
        ))
        self.logger.addHandler(ch)

        # Also configure child loggers to use same handlers
        for name in ("linkedin_info", "company_profiler", "sitemap_counter",
                     "tech_spy", "osint_dorks"):
            child = logging.getLogger(name)
            child.setLevel(logging.DEBUG)
            child.handlers.clear()
            child.addHandler(fh)
            child.addHandler(ch)

    def phase_start(self, phase_num: int, phase_name: str) -> float:
        self.logger.info(f"\n{'═' * 60}")
        self.logger.info(f"  PHASE {phase_num}: {phase_name}")
        self.logger.info(f"{'═' * 60}")
        return time.perf_counter()

    def phase_end(self, phase_num: int, phase_name: str, t0: float, success: bool = True):
        elapsed = time.perf_counter() - t0
        self.metadata["timings"][f"phase_{phase_num}"] = {
            "name": phase_name,
            "elapsed_seconds": round(elapsed, 2),
            "success": success,
        }
        if success:
            self.metadata["phases_completed"].append(phase_name)
            self.logger.info(f"  ✓ Phase {phase_num} complete ({elapsed:.1f}s)")
        else:
            self.metadata["phases_failed"].append(phase_name)
            self.logger.error(f"  ✗ Phase {phase_num} FAILED ({elapsed:.1f}s)")

    def save_metadata(self):
        self.metadata["end_time"] = datetime.now().isoformat()
        total = sum(
            v["elapsed_seconds"] for v in self.metadata["timings"].values()
        )
        self.metadata["total_elapsed_seconds"] = round(total, 2)
        path = self.output_dir / f"orquestador_metadata_{self.timestamp}.json"
        path.write_text(json.dumps(self.metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        self.logger.info(f"Metadata saved → {path}")

    @property
    def log(self):
        return self.logger
