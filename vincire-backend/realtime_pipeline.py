"""
realtime_pipeline.py — Real OSINT pipeline runner for the Vincire backend.

Replaces the previous api_mock.py. Executes the *real* pipeline that now lives
inside vincire-backend/pipeline/ (config, phases, helpers, utils, prompts),
tracking phase progress and logs in memory so the frontend can poll them.

Each run executes in its own thread with its own asyncio event loop. The
structured result (person, sections, metadata, cold-email & linkedin reports)
is exposed through the same interface the API previously used:

    pipeline_runs.start(input)            -> run_id
    pipeline_runs.status(run_id)          -> {status, current_phase, phases, logs}
    pipeline_runs.report(run_id)          -> {sections, metadata, person, domain}
    pipeline_runs.generate_cold_email(id) -> {report}
    pipeline_runs.generate_linkedin(id)   -> {report}
"""

import asyncio
import logging
import os
import re
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from strip_markdown import strip_bold, strip_bold_from_dict
from sector_classifier import classify_from_profile_data
from job_normalizer import normalize_job
from language_detector import detect_native_language, get_secondary_languages
from degree_normalizer import extract_education_data

# ─────────────────────────────────────────────────────────────────────────────
# PATH + ENV SETUP — make the embedded pipeline importable
# ─────────────────────────────────────────────────────────────────────────────

BACKEND_DIR = Path(__file__).resolve().parent
PIPELINE_DIR = BACKEND_DIR / "pipeline"
RUNS_DIR = BACKEND_DIR / ".runs"

for p in (str(PIPELINE_DIR), str(PIPELINE_DIR / "helpers")):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from dotenv import load_dotenv
    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass

# Playwright (used by the scraper) needs the Proactor loop on Windows for subprocess support.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

# ─────────────────────────────────────────────────────────────────────────────
# PIPELINE IMPORTS
# ─────────────────────────────────────────────────────────────────────────────

from utils.logger import OrchestrationLogger
from utils.cost_tracker import get_tracker
from utils.company_cache import (
    has_company_cache,
    get_company_cache,
    save_company_results,
    save_empresa_osint,
    save_empresa_analysis,
)
from phases.phase1_linkedin import extract_linkedin
from phases.phase2_mapping import map_profile
from phases.phase3_domain import discover_domain
from phases.phase4_company import run_company_intelligence
from phases.phase5_dorks import run_osint_dorks
from phases.phase6_ai_persona import analyze_persona
from phases.phase6b_ai_linkedin_content import analyze_posts, analyze_comments
from phases.phase7_ai_empresa import analyze_empresa
from phases.phase8_report import generate_report
from phases.phase9_sales_report import generate_sales_report
from phases.phase10_linkedin_report import generate_linkedin_report

LOGGER_NAMES = (
    "orquestador", "gemini_client", "linkedin_info",
    "company_profiler", "sitemap_counter", "tech_spy", "osint_dorks",
)

PHASES = [
    {"key": "p1", "name": "LinkedIn Extraction"},
    {"key": "p2", "name": "Profile Mapping"},
    {"key": "p3", "name": "Domain Discovery"},
    {"key": "p4", "name": "Company Intelligence"},
    {"key": "p5", "name": "OSINT Dorks"},
    {"key": "p6", "name": "AI Persona Analysis"},
    {"key": "p6b", "name": "LinkedIn Content Analysis"},
    {"key": "p7", "name": "AI Company Analysis"},
    {"key": "p8", "name": "Final Report"},
    {"key": "p9", "name": "Sales & LinkedIn Reports"},
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rlog(run: dict, message: str, level: str = "INFO") -> None:
    """Write a log entry directly to the run's in-memory buffer."""
    run["logs"].append({"level": level, "message": message, "timestamp": _now()})


def _normalise_domain(raw: str) -> str:
    raw = (raw or "").strip()
    raw = re.sub(r"^https?://", "", raw)
    raw = re.sub(r"^www\.", "", raw)
    raw = raw.split("/")[0].split("?")[0].split("#")[0]
    return raw.strip().lower()


# ─────────────────────────────────────────────────────────────────────────────
# LOG CAPTURE
# ─────────────────────────────────────────────────────────────────────────────

class _RunLogHandler(logging.Handler):
    """Forwards pipeline log records into a run's in-memory log buffer."""

    def __init__(self, run: dict):
        super().__init__(level=logging.INFO)
        self._run = run

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._run["logs"].append({
                "level": record.levelname,
                "message": record.getMessage(),
                "timestamp": _now(),
            })
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# SECTION / METADATA BUILDERS
# ─────────────────────────────────────────────────────────────────────────────

def _profile_section(pd: dict) -> str:
    loc = pd.get("location", {})
    if isinstance(loc, dict):
        loc = loc.get("full") or ", ".join(
            v for v in (loc.get("city"), loc.get("country")) if v
        )
    lines = [
        f"Nombre: {pd.get('fullname', 'N/A')}",
        f"Headline: {pd.get('headline', 'N/A')}",
        f"Ubicación: {loc or 'N/A'}",
        f"Empresa actual: {pd.get('company', 'N/A')}",
        f"Cargo actual: {pd.get('title', 'N/A')}",
    ]
    about = (pd.get("about") or "").strip()
    if about:
        lines.append(f"\nAcerca de:\n{about}")

    experience = pd.get("experience", [])[:5]
    if experience:
        lines.append("\nExperiencia reciente:")
        for exp in experience:
            lines.append(
                f"  • {exp.get('title', 'N/A')} en {exp.get('company', 'N/A')} "
                f"({exp.get('duration', 'N/A')})"
            )

    education = pd.get("education", [])[:3]
    if education:
        lines.append("\nEducación:")
        for edu in education:
            lines.append(f"  • {edu.get('school', 'N/A')}: {edu.get('degree', 'N/A')}")
    return "\n".join(lines)


def _company_section(domain: str, company_results: dict) -> str:
    lines = [f"Dominio: {domain}", ""]
    profile = company_results.get("company_profile", "")
    lines.append(profile or "[No disponible]")

    sitemap = company_results.get("sitemap_report", {})
    if isinstance(sitemap, dict) and not sitemap.get("error"):
        total = sitemap.get("total_urls")
        if total is not None:
            lines.append(f"\nPáginas en sitemap: {total:,}")

    tech = _tech_stack(company_results)
    if tech:
        lines.append(f"\nTecnologías detectadas: {', '.join(tech)}")
    return "\n".join(lines)


def _tech_stack(company_results: dict) -> list:
    seen = []
    for entry in company_results.get("tech_spy", []) or []:
        if isinstance(entry, dict):
            for t in entry.get("technologies", []) or []:
                if t and t not in seen:
                    seen.append(t)
    return seen


# ─────────────────────────────────────────────────────────────────────────────
# RUNNER
# ─────────────────────────────────────────────────────────────────────────────

class PipelineRuns:
    def __init__(self):
        self._runs: dict[str, dict] = {}

    # ── public API ──────────────────────────────────────────────────────────
    def start(self, input: dict) -> str:
        run_id = f"run_{int(time.time() * 1000)}"
        phases = [
            {"key": p["key"], "name": p["name"], "order": i + 1,
             "status": "waiting", "started_at": None, "completed_at": None}
            for i, p in enumerate(PHASES)
        ]
        self._runs[run_id] = {
            "id": run_id,
            "input": input,
            "status": "running",
            "current_phase": None,
            "phases": phases,
            "logs": [{"level": "INFO",
                      "message": f"Pipeline iniciado para {input.get('linkedinUrl', 'URL')}",
                      "timestamp": _now()}],
            "result": None,
            "cold_email": None,
            "linkedin": None,
            "error": None,
            "apify_raw": None,  # {profile, posts, comments} set after phase 1
        }
        thread = threading.Thread(target=self._run_thread, args=(run_id,), daemon=True)
        thread.start()
        return run_id

    def status(self, run_id: str) -> dict:
        run = self._runs.get(run_id)
        if not run:
            raise KeyError("Run not found")
        return {
            "run_id": run_id,
            "status": run["status"],
            "current_phase": run["current_phase"],
            "phases": run["phases"],
            "logs": run["logs"],
            "error": run["error"],
        }

    def report(self, run_id: str) -> dict:
        run = self._runs.get(run_id)
        if not run or not run.get("result"):
            raise KeyError("Report not ready")
        return run["result"]

    def generate_cold_email(self, run_id: str) -> dict:
        run = self._runs.get(run_id)
        return {"report": (run or {}).get("cold_email") or ""}

    def generate_linkedin(self, run_id: str) -> dict:
        run = self._runs.get(run_id)
        return {"report": (run or {}).get("linkedin") or ""}

    def apify_raw(self, run_id: str) -> dict:
        run = self._runs.get(run_id)
        return (run or {}).get("apify_raw") or {}

    # ── internals ───────────────────────────────────────────────────────────
    def _run_thread(self, run_id: str):
        run = self._runs[run_id]
        try:
            asyncio.run(self._orchestrate(run_id))
        except Exception as exc:  # noqa: BLE001
            run["status"] = "error"
            run["error"] = str(exc)
            _rlog(run, f"Pipeline abortado: {exc}", "ERROR")
            tb = traceback.format_exc()
            for line in tb.splitlines()[-6:]:
                if line.strip():
                    _rlog(run, line, "ERROR")

    def _set_phase(self, run: dict, key: str, status: str):
        for ph in run["phases"]:
            if ph["key"] == key:
                ph["status"] = status
                if status == "active":
                    ph["started_at"] = _now()
                    run["current_phase"] = ph["name"]
                elif status in ("completed", "error"):
                    ph["completed_at"] = _now()
                break

    async def _orchestrate(self, run_id: str):
        run = self._runs[run_id]
        inp = run["input"]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = RUNS_DIR / run_id
        output_dir.mkdir(parents=True, exist_ok=True)

        # Reset shared cost tracker for this run.
        tracker = get_tracker()
        tracker.gemini_calls.clear()
        tracker.serper_queries.clear()

        olog = OrchestrationLogger(output_dir, timestamp)
        log = olog.log
        capture = _RunLogHandler(run)
        for name in LOGGER_NAMES:
            logging.getLogger(name).addHandler(capture)

        try:
            apify_token = os.environ.get("APIFY_TOKEN", "")
            gemini_key = os.environ.get("GEMINI_API_KEY", "")
            serper_key = os.environ.get("SERPER_API_KEY", "")
            missing = [k for k, v in {
                "APIFY_TOKEN": apify_token,
                "GEMINI_API_KEY": gemini_key,
                "SERPER_API_KEY": serper_key,
            }.items() if not v]
            if missing:
                raise RuntimeError(f"Faltan claves API: {', '.join(missing)}. Configúralas en vincire-backend/.env")

            posts_limit = int(inp.get("postsLimit", 25) or 0)
            comments_limit = int(inp.get("commentsLimit", 30) or 0)
            num_results = int(inp.get("numResults", 5) or 5)
            skip_scrape = bool(inp.get("skipScrape", False))
            linkedin_url = inp.get("linkedinUrl", "")
            user_domain = inp.get("domain", "")

            # ── Phase 1: LinkedIn Extraction (fatal) ──
            self._set_phase(run, "p1", "active")
            _rlog(run, "[Phase 1] Iniciando extracción de LinkedIn...")
            t0 = olog.phase_start(1, "LinkedIn Extraction")
            try:
                profile_items, posts_items, comments_items = await asyncio.to_thread(
                    extract_linkedin,
                    linkedin_url, apify_token, output_dir, timestamp,
                    posts_limit, comments_limit, olog,
                )
                elapsed = time.perf_counter() - t0
                olog.phase_end(1, "LinkedIn Extraction", t0)
                self._set_phase(run, "p1", "completed")
                _rlog(run, f"[Phase 1] LinkedIn extraído — perfil + {len(posts_items)} posts + {len(comments_items)} comentarios ({elapsed:.1f}s)")
                run["apify_raw"] = {
                    "profile": profile_items,
                    "posts": posts_items,
                    "comments": comments_items,
                }
            except Exception as exc:
                olog.phase_end(1, "LinkedIn Extraction", t0, success=False)
                self._set_phase(run, "p1", "error")
                _rlog(run, f"[Phase 1] ERROR: {exc}", "ERROR")
                raise RuntimeError(f"Phase 1 (LinkedIn) falló: {exc}") from exc

            # ── Phase 2: Profile Mapping (fatal) ──
            self._set_phase(run, "p2", "active")
            _rlog(run, "[Phase 2] Mapeando perfil LinkedIn...")
            t0 = olog.phase_start(2, "Profile Data Mapping")
            try:
                profile_data = map_profile(profile_items, olog)
                if not profile_data:
                    raise ValueError("Profile mapping returned empty data")
                elapsed = time.perf_counter() - t0
                olog.phase_end(2, "Profile Data Mapping", t0)
                self._set_phase(run, "p2", "completed")
                _rlog(run, f"[Phase 2] Perfil mapeado: {profile_data.get('fullname', '?')} — {profile_data.get('title', '?')} @ {profile_data.get('company', '?')} ({elapsed:.1f}s)")
            except Exception as exc:
                olog.phase_end(2, "Profile Data Mapping", t0, success=False)
                self._set_phase(run, "p2", "error")
                _rlog(run, f"[Phase 2] ERROR: {exc}", "ERROR")
                raise RuntimeError(f"Phase 2 (Mapping) falló: {exc}") from exc

            # ── Phase 3: Domain Discovery ──
            self._set_phase(run, "p3", "active")
            if user_domain:
                domain = _normalise_domain(user_domain)
                _rlog(run, f"[Phase 3] Dominio proporcionado: {domain} (fase omitida)")
                log.info(f"Dominio proporcionado por el usuario (fase 3 omitida): {domain}")
                self._set_phase(run, "p3", "completed")
            else:
                _rlog(run, "[Phase 3] Descubriendo dominio corporativo...")
                t0 = olog.phase_start(3, "Domain Discovery")
                try:
                    domain = await discover_domain(profile_data, gemini_key, olog)
                    elapsed = time.perf_counter() - t0
                    log.info(f"Dominio resuelto: {domain}")
                    olog.phase_end(3, "Domain Discovery", t0)
                    self._set_phase(run, "p3", "completed")
                    _rlog(run, f"[Phase 3] Dominio detectado: {domain} ({elapsed:.1f}s)")
                except Exception as exc:
                    olog.phase_end(3, "Domain Discovery", t0, success=False)
                    self._set_phase(run, "p3", "error")
                    _rlog(run, f"[Phase 3] ERROR: {exc}", "ERROR")
                    raise RuntimeError(f"Phase 3 (Domain) falló: {exc}") from exc

            company_cache = get_company_cache(output_dir, domain) if has_company_cache(output_dir, domain) else None
            if company_cache:
                _rlog(run, f"[Phase 4] Caché de empresa encontrada para {domain}, omitiendo scraping")

            # ── Phase 4: Company Intelligence ──
            self._set_phase(run, "p4", "active")
            _rlog(run, f"[Phase 4] Analizando inteligencia corporativa: {domain}...")
            t0 = olog.phase_start(4, "Company Intelligence")
            try:
                if company_cache:
                    company_results = company_cache["company_results"]
                else:
                    company_results = await run_company_intelligence(
                        domain=domain, output_dir=output_dir,
                        gemini_key=gemini_key, logger=olog,
                    )
                    save_company_results(output_dir, domain, company_results)
                elapsed = time.perf_counter() - t0
                olog.phase_end(4, "Company Intelligence", t0)
                self._set_phase(run, "p4", "completed")
                tech = _tech_stack(company_results)
                _rlog(run, f"[Phase 4] Empresa analizada — {len(tech)} tecnologías detectadas ({elapsed:.1f}s)")
                if tech:
                    _rlog(run, f"[Phase 4] Tech stack: {', '.join(tech[:10])}{'...' if len(tech) > 10 else ''}")
            except Exception as exc:
                log.error(f"Phase 4 error: {exc}\n{traceback.format_exc()}")
                company_results = {"company_profile": "[Error]", "sitemap_report": {}, "tech_spy": []}
                olog.phase_end(4, "Company Intelligence", t0, success=False)
                self._set_phase(run, "p4", "error")
                _rlog(run, f"[Phase 4] ERROR (continuando): {exc}", "WARNING")

            # ── Phase 5: OSINT Dorks ──
            self._set_phase(run, "p5", "active")
            _rlog(run, "[Phase 5] Ejecutando OSINT Google Dorks...")
            t0 = olog.phase_start(5, "OSINT Google Dorks")
            persona_path = empresa_path = None
            try:
                empresa_source = company_cache["empresa_osint_path"] if company_cache else None
                persona_path, empresa_path = await run_osint_dorks(
                    profile_data=profile_data, domain=domain, serper_key=serper_key,
                    output_dir=output_dir, timestamp=timestamp, skip_scrape=skip_scrape,
                    num_results=num_results, logger=olog, empresa_source_path=empresa_source,
                )
                if not company_cache and empresa_path:
                    save_empresa_osint(output_dir, domain, empresa_path)
                elapsed = time.perf_counter() - t0
                olog.phase_end(5, "OSINT Google Dorks", t0)
                self._set_phase(run, "p5", "completed")
                _rlog(run, f"[Phase 5] OSINT completado ({elapsed:.1f}s)")
            except Exception as exc:
                log.error(f"Phase 5 error: {exc}\n{traceback.format_exc()}")
                olog.phase_end(5, "OSINT Google Dorks", t0, success=False)
                self._set_phase(run, "p5", "error")
                _rlog(run, f"[Phase 5] ERROR (continuando): {exc}", "WARNING")

            # ── Phases 6 + 6b + 7: run all AI analyses in parallel ──
            self._set_phase(run, "p6", "active")
            self._set_phase(run, "p6b", "active")
            self._set_phase(run, "p7", "active")
            _rlog(run, "[Phase 6/6b/7] Ejecutando análisis IA en paralelo (persona + posts + empresa)...")
            t0_ai = time.perf_counter()

            async def _run_p6():
                t0 = olog.phase_start(6, "AI Analysis — Persona")
                try:
                    result = await analyze_persona(persona_path, gemini_key, olog)
                    olog.phase_end(6, "AI Analysis — Persona", t0)
                    self._set_phase(run, "p6", "completed")
                    _rlog(run, f"[Phase 6] Persona ✓ ({time.perf_counter()-t0:.1f}s)")
                    return result
                except Exception as exc:
                    log.error(f"Phase 6 error: {exc}\n{traceback.format_exc()}")
                    olog.phase_end(6, "AI Analysis — Persona", t0, success=False)
                    self._set_phase(run, "p6", "error")
                    _rlog(run, f"[Phase 6] ERROR: {exc}", "ERROR")
                    return f"[Error en análisis: {exc}]"

            async def _run_p6b():
                t0 = olog.phase_start("6b", "AI Analysis — LinkedIn Posts & Comments")
                try:
                    p, c = await asyncio.gather(
                        analyze_posts(posts_items, gemini_key, olog),
                        analyze_comments(comments_items, gemini_key, olog),
                    )
                    olog.phase_end("6b", "AI Analysis — LinkedIn Posts & Comments", t0)
                    self._set_phase(run, "p6b", "completed")
                    _rlog(run, f"[Phase 6b] Posts/comentarios ✓ ({time.perf_counter()-t0:.1f}s)")
                    return p, c
                except Exception as exc:
                    log.error(f"Phase 6b error: {exc}\n{traceback.format_exc()}")
                    olog.phase_end("6b", "AI Analysis — LinkedIn Posts & Comments", t0, success=False)
                    self._set_phase(run, "p6b", "error")
                    _rlog(run, f"[Phase 6b] ERROR: {exc}", "ERROR")
                    return f"[Error posts: {exc}]", f"[Error comentarios: {exc}]"

            async def _run_p7():
                t0 = olog.phase_start(7, "AI Analysis — Empresa")
                try:
                    if company_cache:
                        result = company_cache["empresa_analysis"]
                        _rlog(run, "[Phase 7] Empresa ✓ (caché)")
                    else:
                        result = await analyze_empresa(empresa_path, gemini_key, olog)
                        save_empresa_analysis(output_dir, domain, result)
                    olog.phase_end(7, "AI Analysis — Empresa", t0)
                    self._set_phase(run, "p7", "completed")
                    _rlog(run, f"[Phase 7] Empresa ✓ ({time.perf_counter()-t0:.1f}s)")
                    return result
                except Exception as exc:
                    log.error(f"Phase 7 error: {exc}\n{traceback.format_exc()}")
                    olog.phase_end(7, "AI Analysis — Empresa", t0, success=False)
                    self._set_phase(run, "p7", "error")
                    _rlog(run, f"[Phase 7] ERROR: {exc}", "ERROR")
                    return f"[Error en análisis: {exc}]"

            (persona_analysis, (posts_analysis, comments_analysis), empresa_analysis) = await asyncio.gather(
                _run_p6(), _run_p6b(), _run_p7()
            )
            _rlog(run, f"[Phase 6/6b/7] Todos los análisis IA completados ({time.perf_counter()-t0_ai:.1f}s total)")

            # ── Phase 8: Final Report ──
            self._set_phase(run, "p8", "active")
            _rlog(run, "[Phase 8] Generando reporte final OSINT...")
            t0 = olog.phase_start(8, "Report Generation")
            try:
                generate_report(
                    profile_data=profile_data, domain=domain, company_results=company_results,
                    persona_analysis=persona_analysis, empresa_analysis=empresa_analysis,
                    posts_analysis=posts_analysis, comments_analysis=comments_analysis,
                    output_dir=output_dir, timestamp=timestamp, logger=olog,
                )
                elapsed = time.perf_counter() - t0
                olog.phase_end(8, "Report Generation", t0)
                self._set_phase(run, "p8", "completed")
                _rlog(run, f"[Phase 8] Reporte OSINT generado ({elapsed:.1f}s)")
            except Exception as exc:
                log.error(f"Phase 8 error: {exc}\n{traceback.format_exc()}")
                olog.phase_end(8, "Report Generation", t0, success=False)
                self._set_phase(run, "p8", "error")
                _rlog(run, f"[Phase 8] ERROR: {exc}", "ERROR")

            # ── Phase 9 + 10: Sales & LinkedIn reports ──
            self._set_phase(run, "p9", "active")
            cold_email = linkedin_report = ""
            _rlog(run, "[Phase 9] Generando reporte de ventas (Cold Email)...")
            t0 = olog.phase_start(9, "Sales Report Generation")
            try:
                sales_path = await generate_sales_report(
                    profile_data=profile_data, posts_items=posts_items,
                    comments_items=comments_items, empresa_path=empresa_path,
                    company_results=company_results, output_dir=output_dir,
                    timestamp=timestamp, gemini_key=gemini_key, logger=olog,
                )
                cold_email = Path(sales_path).read_text(encoding="utf-8")
                elapsed = time.perf_counter() - t0
                olog.phase_end(9, "Sales Report Generation", t0)
                _rlog(run, f"[Phase 9] Reporte Cold Email generado ({elapsed:.1f}s)")
            except Exception as exc:
                log.error(f"Phase 9 error: {exc}\n{traceback.format_exc()}")
                cold_email = f"[Error generando reporte de ventas: {exc}]"
                olog.phase_end(9, "Sales Report Generation", t0, success=False)
                _rlog(run, f"[Phase 9] ERROR: {exc}", "ERROR")

            _rlog(run, "[Phase 10] Generando reporte LinkedIn Social-Selling...")
            t0 = olog.phase_start(10, "LinkedIn Social-Selling Report")
            try:
                linkedin_path = await generate_linkedin_report(
                    profile_data=profile_data, posts_items=posts_items,
                    comments_items=comments_items, empresa_path=empresa_path,
                    company_results=company_results, output_dir=output_dir,
                    timestamp=timestamp, gemini_key=gemini_key, logger=olog,
                )
                linkedin_report = Path(linkedin_path).read_text(encoding="utf-8")
                elapsed = time.perf_counter() - t0
                olog.phase_end(10, "LinkedIn Social-Selling Report", t0)
                _rlog(run, f"[Phase 10] Reporte LinkedIn generado ({elapsed:.1f}s)")
            except Exception as exc:
                log.error(f"Phase 10 error: {exc}\n{traceback.format_exc()}")
                linkedin_report = f"[Error generando reporte LinkedIn: {exc}]"
                olog.phase_end(10, "LinkedIn Social-Selling Report", t0, success=False)
                _rlog(run, f"[Phase 10] ERROR: {exc}", "ERROR")
            self._set_phase(run, "p9", "completed")

            # ── Cost report ──
            cost_report = ""
            try:
                cost_path = tracker.generate_report(
                    output_dir=output_dir, timestamp=timestamp,
                    profile_name=profile_data.get("fullname", "prospect"),
                )
                cost_report = Path(cost_path).read_text(encoding="utf-8")
                _rlog(run, "─" * 50)
                _rlog(run, "COSTO DEL PIPELINE:")
                for line in cost_report.splitlines():
                    if line.strip():
                        _rlog(run, line)
            except Exception as exc:
                log.error(f"Cost report error: {exc}")
                _rlog(run, f"[Costos] ERROR generando reporte de costos: {exc}", "WARNING")

            # ── Extended person data ──
            loc = profile_data.get("location", {})
            if isinstance(loc, dict):
                city = loc.get("city") or ""
                country = loc.get("country") or ""
            else:
                city = ""
                country = str(loc or "")

            university = ""
            for edu in (profile_data.get("education") or []):
                school = edu.get("school", "") or ""
                degree = edu.get("degree", "") or ""
                if school:
                    university = f"{degree} — {school}".strip(" — ") if degree else school
                    break

            tech_list = _tech_stack(company_results)

            # ── Sector classification ──
            sector = classify_from_profile_data(
                profile_data,
                company_profile_text=company_results.get("company_profile", ""),
            )

            # ── Job normalization ──
            job_norm = normalize_job(profile_data.get("title", "") or profile_data.get("headline", ""))

            # ── Language detection ──
            _raw_profile_item = profile_items[0] if profile_items else {}
            _lang_result = detect_native_language(_raw_profile_item)
            _secondary_langs = get_secondary_languages(_raw_profile_item)

            # ── Education extraction ──
            _edu_data = extract_education_data(_raw_profile_item)
            _schools = list(dict.fromkeys(e["school"] for e in _edu_data if e["school"]))
            _canonical_fields = list(dict.fromkeys(e["canonical_field"] for e in _edu_data if e["canonical_field"]))

            # ── Strip bold markers from all text sections ──
            sections_clean = {
                "linkedin_profile": strip_bold(_profile_section(profile_data)),
                "posts_analysis": strip_bold(posts_analysis),
                "comments_analysis": strip_bold(comments_analysis),
                "osint_persona": strip_bold(persona_analysis),
                "company_profile": strip_bold(_company_section(domain, company_results)),
                "osint_empresa": strip_bold(empresa_analysis),
            }

            # ── Assemble final structured result ──
            run["cold_email"] = strip_bold(cold_email)
            run["linkedin"] = strip_bold(linkedin_report)
            run["result"] = {
                "person": {
                    "fullname": profile_data.get("fullname", ""),
                    "firstName": profile_data.get("first_name", ""),
                    "lastName": profile_data.get("last_name", ""),
                    "headline": profile_data.get("headline", ""),
                    "company": profile_data.get("company", ""),
                    "title": profile_data.get("title", ""),
                    "role_function": job_norm["role_function"],
                    "seniority": job_norm["seniority"],
                    "city": city,
                    "country": country,
                    "university": university,
                    "technologies": tech_list,
                    "picture_url": profile_data.get("profile_picture_url", ""),
                    "profile_url": (
                        f"https://www.linkedin.com/in/{profile_data['public_identifier']}"
                        if profile_data.get("public_identifier")
                        else linkedin_url
                    ),
                    "native_language": _lang_result["native_language"],
                    "secondary_languages": _secondary_langs,
                    "schools": _schools,
                    "canonical_fields": _canonical_fields,
                    "company_website": f"https://{domain}" if domain else "",
                },
                "domain": domain,
                "sections": sections_clean,
                "metadata": {
                    "tech_stack": tech_list,
                    "sitemap_count": int((company_results.get("sitemap_report") or {}).get("total_urls", 0) or 0),
                    "posts_count": len(posts_items),
                    "comments_count": len(comments_items),
                    "cost_report": cost_report,
                },
                "sector": sector,
            }
            run["status"] = "completed"
            run["current_phase"] = None
            olog.save_metadata()
            _rlog(run, f"Pipeline completado. Sector: {sector}")
            log.info(f"Pipeline completado. Sector detectado: {sector}")
        finally:
            for name in LOGGER_NAMES:
                logging.getLogger(name).removeHandler(capture)


pipeline_runs = PipelineRuns()
