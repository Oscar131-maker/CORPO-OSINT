"""
bulk_processor.py — DB-backed, resumable bulk pipeline runner.

Design goals (chosen approach: DB-backed persistent queue, no Redis/Celery):
    - Each bulk job and every one of its rows lives in PostgreSQL (BulkJob.rows).
    - A single background worker thread processes one job at a time, and within a
      job processes rows SEQUENTIALLY (safest for API rate-limits / cost spikes).
    - State is persisted to the DB *after every row*, so a crash / restart / closed
      page never loses progress. On startup `resume_interrupted()` re-enqueues any
      job still marked running/pending and continues from the first unfinished row.
    - 72h cache reuse: if a fresh Analysis already exists for a row's LinkedIn URL,
      the row is linked to it instead of re-running the pipeline (saves resources).
    - Every finished row creates a normal Analysis record, so bulk results show up
      in the regular history with full sections, logs, chips, cache, etc.
"""

import queue
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone, timedelta

from sqlalchemy import select, desc
from sqlalchemy.orm.attributes import flag_modified

from database import SyncSessionLocal
from models import BulkJob, Analysis, UserSettings
from realtime_pipeline import pipeline_runs
from email_service import send_bulk_complete_email
from job_normalizer import normalize_job

try:
    from pipeline.utils.gemini_client import RateLimitError as _GeminiRateLimitError
except Exception:
    _GeminiRateLimitError = None  # graceful fallback


def _is_rate_limit_exc(exc: Exception) -> bool:
    if _GeminiRateLimitError and isinstance(exc, _GeminiRateLimitError):
        return True
    msg = str(exc).lower()
    return any(k in msg for k in ("429", "quota", "rate limit", "resource_exhausted", "too many requests", "gemini rate-limit"))

CACHE_HOURS = 72
ROW_TIMEOUT_SECONDS = 60 * 30  # safety cap per row
POLL_INTERVAL = 2.0


def _now():
    return datetime.now(timezone.utc)


class BulkRunner:
    def __init__(self):
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()
        self._enqueued: set[str] = set()

    # ── public API ───────────────────────────────────────────────────────────
    def enqueue(self, job_id: str):
        with self._lock:
            if job_id in self._enqueued:
                return
            self._enqueued.add(job_id)
            self._queue.put(job_id)
            self._ensure_worker()

    def resume_interrupted(self):
        """Re-enqueue jobs that were running/pending when the server stopped."""
        with SyncSessionLocal() as db:
            rows = db.execute(
                select(BulkJob).where(BulkJob.status.in_(["running", "pending"]))
            ).scalars().all()
            for job in rows:
                # mark any 'running' row back to 'pending' so it is retried
                changed = False
                for r in (job.rows or []):
                    if r.get("status") == "running":
                        r["status"] = "pending"
                        changed = True
                if changed:
                    flag_modified(job, "rows")
                job.status = "pending"
                db.add(job)
            db.commit()
            ids = [j.id for j in rows]
        for jid in ids:
            self.enqueue(jid)
        return ids

    # ── worker plumbing ────────────────────────────────────────────────────────
    def _ensure_worker(self):
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._worker_loop, daemon=True)
            self._worker.start()

    def _worker_loop(self):
        while True:
            try:
                job_id = self._queue.get(timeout=5)
            except queue.Empty:
                continue
            try:
                self._process_job(job_id)
            except Exception:
                traceback.print_exc()
            finally:
                with self._lock:
                    self._enqueued.discard(job_id)
                self._queue.task_done()

    # ── job processing ──────────────────────────────────────────────────────────
    def _process_job(self, job_id: str):
        with SyncSessionLocal() as db:
            job = db.get(BulkJob, job_id)
            if not job or job.status in ("completed", "failed"):
                return
            job.status = "running"
            if not job.started_at:
                job.started_at = _now()
            db.add(job)
            db.commit()

            rows = list(job.rows or [])
            config = job.config or {}

            for i, row in enumerate(rows):
                if row.get("status") in ("completed", "skipped"):
                    continue

                row["status"] = "running"
                rows[i] = row
                job.rows = list(rows)
                flag_modified(job, "rows")
                db.add(job)
                db.commit()

                def _persist_run(rid, _i=i, _row=row):
                    _row["run_id"] = rid
                    rows[_i] = _row
                    job.rows = list(rows)
                    flag_modified(job, "rows")
                    db.add(job)
                    db.commit()

                t0 = time.time()
                try:
                    analysis_id = self._process_row(db, row, config, on_run_started=_persist_run)
                    row["analysis_id"] = analysis_id
                    row["status"] = "completed"
                    row["error"] = None
                    job.completed_rows = (job.completed_rows or 0) + 1
                except Exception as exc:  # noqa: BLE001
                    if _is_rate_limit_exc(exc):
                        row["status"] = "skipped"
                        row["error"] = "Rate-limit de Gemini alcanzado — fila omitida"
                        print(f"[bulk] Row {i} skipped: Gemini rate-limit ({exc})")
                    else:
                        row["status"] = "failed"
                        row["error"] = str(exc)
                        job.failed_rows = (job.failed_rows or 0) + 1
                        traceback.print_exc()

                row["duration"] = round(time.time() - t0, 1)
                row.pop("run_id", None)  # remove stale run_id so /logs endpoint sees no active run
                rows[i] = row
                job.rows = list(rows)
                flag_modified(job, "rows")
                db.add(job)
                db.commit()

            # finalise
            done = sum(1 for r in rows if r.get("status") in ("completed", "skipped"))
            failed = sum(1 for r in rows if r.get("status") == "failed")
            job.status = "failed" if (failed and failed == len(rows)) else "completed"
            job.finished_at = _now()
            db.add(job)
            db.commit()

            self._notify_completion(db, job)

    def _notify_completion(self, db, job: BulkJob):
        """Email the user a download link once, when the job finishes."""
        if job.email_sent:
            return
        settings = db.get(UserSettings, "default")
        to_email = settings.email if settings else None
        job_payload = {
            "id": job.id,
            "total_rows": job.total_rows or 0,
            "completed_rows": job.completed_rows or 0,
            "failed_rows": job.failed_rows or 0,
        }
        display_name = job.name or job.filename
        sent = send_bulk_complete_email(to_email, display_name, job_payload)
        if sent:
            job.email_sent = 1
            db.add(job)
            db.commit()

    def _process_row(self, db, row: dict, config: dict, on_run_started=None) -> str:
        """Run (or reuse cached) pipeline for a single row; return analysis_id."""
        linkedin_url = row.get("linkedin_url", "")
        domain = row.get("domain", "") or ""

        # ── 72h cache reuse ──
        find_emails = config.get("findEmails", False)
        cutoff = _now() - timedelta(hours=CACHE_HOURS)
        cached = db.execute(
            select(Analysis)
            .where(Analysis.linkedin_url == linkedin_url)
            .where(Analysis.timestamp >= cutoff)
            .order_by(desc(Analysis.timestamp))
            .limit(1)
        ).scalar_one_or_none()
        if cached:
            # If email discovery requested but cached analysis has no email yet,
            # run the finder now and update the cached record.
            if find_emails and not (cached.person or {}).get("validated_email"):
                self._run_email_finder(db, cached, domain)
            return cached.id

        # ── run pipeline ──
        pipeline_input = {
            "linkedinUrl": linkedin_url,
            "domain": domain,
            "postsLimit": config.get("postsLimit", 10),      # bulk default: 10 (vs 25 individual)
            "commentsLimit": config.get("commentsLimit", 15), # bulk default: 15 (vs 30 individual)
            "numResults": config.get("numResults", 5),
            "skipScrape": config.get("skipScrape", False),
        }
        run_id = pipeline_runs.start(pipeline_input)
        if on_run_started:
            try:
                on_run_started(run_id)
            except Exception:  # noqa: BLE001
                traceback.print_exc()

        deadline = time.time() + ROW_TIMEOUT_SECONDS
        while True:
            status = pipeline_runs.status(run_id)
            if status["status"] == "completed":
                break
            if status["status"] == "error":
                raise RuntimeError(status.get("error") or "Pipeline falló")
            if time.time() > deadline:
                raise TimeoutError("La fila excedió el tiempo máximo de ejecución")
            time.sleep(POLL_INTERVAL)

        report = pipeline_runs.report(run_id)
        cold = pipeline_runs.generate_cold_email(run_id).get("report", "")
        linkedin = pipeline_runs.generate_linkedin(run_id).get("report", "")
        logs = pipeline_runs.status(run_id).get("logs", [])
        apify_raw = pipeline_runs.apify_raw(run_id)

        meta = report.get("metadata", {})
        analysis = Analysis(
            id=str(uuid.uuid4()),
            run_id=run_id,
            linkedin_url=linkedin_url,
            domain=report.get("domain") or domain or "Sin dominio",
            person=report.get("person", {}),
            sections=report.get("sections", {}),
            cold_email_report=cold,
            linkedin_report=linkedin,
            report_meta={
                "tech_stack": meta.get("tech_stack", []),
                "sitemap_count": meta.get("sitemap_count", 0),
                "posts_count": meta.get("posts_count", 0),
                "comments_count": meta.get("comments_count", 0),
                "cost_report": meta.get("cost_report", ""),
            },
            sector=report.get("sector"),
            logs=logs,
            apify_raw=apify_raw if apify_raw else None,
            role_function=(report.get("person") or {}).get("role_function"),
            seniority=(report.get("person") or {}).get("seniority"),
        )
        db.add(analysis)
        db.commit()
        db.refresh(analysis)

        # ── Email discovery (optional) ──
        if find_emails:
            self._run_email_finder(db, analysis, domain)

        return analysis.id


    def _run_email_finder(self, db, analysis, fallback_domain: str):
        """Run the email finder on an existing Analysis and persist the result."""
        try:
            from email_finder import find_and_validate_email
            import re as _re
            from sqlalchemy.orm.attributes import flag_modified as _fm

            person_data = analysis.person or {}
            first_name = (
                person_data.get("firstName")
                or (person_data.get("fullname", "").split()[0] if person_data.get("fullname") else "")
            )
            last_name = (
                person_data.get("lastName")
                or (" ".join(person_data.get("fullname", "").split()[1:]) if person_data.get("fullname") else "")
            )
            clean_domain = _re.sub(r'^https?://', '', analysis.domain or fallback_domain or "")
            clean_domain = _re.sub(r'^www\.', '', clean_domain).split('/')[0].strip()

            if not first_name or not clean_domain:
                print(f"[bulk] Email finder skipped: no first_name or domain")
                return

            email_result = find_and_validate_email(first_name, last_name, clean_domain)
            validated_email = email_result.get("email")
            credits_used = email_result.get("credits_used", 0)
            cost_usd = email_result.get("estimated_cost_usd", 0.0)
            print(f"[bulk] Email finder: {validated_email or 'no encontrado'} — "
                  f"{credits_used} créditos ZeroBounce (${cost_usd:.4f})")

            # attach to person
            analysis.person = dict(analysis.person or {})
            analysis.person["validated_email"] = validated_email
            analysis.person["email_finder_result"] = email_result

            # append to logs
            log_entry = {
                "level": "INFO",
                "message": (
                    f"[Email Finder] {'✓ ' + validated_email if validated_email else 'No encontrado'} "
                    f"— {credits_used} créditos ZeroBounce gastados (${cost_usd:.4f} USD)"
                ),
            }
            current_logs = list(analysis.logs or [])
            current_logs.append(log_entry)
            analysis.logs = current_logs

            _fm(analysis, "person")
            _fm(analysis, "logs")
            db.add(analysis)
            db.commit()
            db.refresh(analysis)
        except Exception as _exc:
            print(f"[bulk] Email finder error: {_exc}")


bulk_runner = BulkRunner()
