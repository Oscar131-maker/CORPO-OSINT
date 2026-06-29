"""
bulk_export.py — Build the downloadable result file for a finished bulk job.

Keeps every original column + row exactly as uploaded, then APPENDS 9 columns:
    - 6 section reports
    - "Reporte Completo" (the 6 joined)
    - "Reporte Cold Email"
    - "Reporte LinkedIn"

Output filename: corpo_osint_<original_basename>.<ext>  (ext chosen by user: xlsx|csv)
"""

import io
import os
from typing import Dict, List, Optional

import pandas as pd

from database import SyncSessionLocal
from models import BulkJob, Analysis

# (section_key, friendly column title)
SECTION_COLUMNS: List[tuple] = [
    ("linkedin_profile", "Perfil LinkedIn"),
    ("posts_analysis", "Análisis de Posts"),
    ("comments_analysis", "Análisis de Comentarios"),
    ("osint_persona", "OSINT Persona"),
    ("company_profile", "Perfil de Empresa"),
    ("osint_empresa", "OSINT Empresa"),
]


def _build_full_report(sections: Dict[str, str]) -> str:
    parts = []
    for key, title in SECTION_COLUMNS:
        content = (sections or {}).get(key) or "Sin datos."
        sep = "=" * 60
        parts.append(f"{sep}\n{title.upper()}\n{sep}\n\n{content}")
    return "\n\n\n".join(parts)


def build_result_dataframe(job: BulkJob, db) -> pd.DataFrame:
    original_columns = job.original_columns or []
    rows = job.rows or []

    # collect analysis records for linked rows
    analysis_ids = [r.get("analysis_id") for r in rows if r.get("analysis_id")]
    analyses: Dict[str, Analysis] = {}
    if analysis_ids:
        found = db.query(Analysis).filter(Analysis.id.in_(analysis_ids)).all()
        analyses = {a.id: a for a in found}

    out_records: List[Dict] = []
    for r in rows:
        record = dict(r.get("data") or {})

        section_vals = {title: "" for _, title in SECTION_COLUMNS}
        full_report = cold_email = linkedin_report = ""
        validated_email = ""

        aid = r.get("analysis_id")
        analysis = analyses.get(aid) if aid else None
        if analysis:
            validated_email = (analysis.person or {}).get("validated_email") or ""
            sections = analysis.sections or {}
            for key, title in SECTION_COLUMNS:
                section_vals[title] = sections.get(key) or ""
            full_report = _build_full_report(sections)
            cold_email = analysis.cold_email_report or ""
            linkedin_report = analysis.linkedin_report or ""
        elif r.get("status") == "skipped":
            note = r.get("error") or "Fila omitida"
            for title in section_vals:
                section_vals[title] = note
        elif r.get("status") == "failed":
            note = f"ERROR: {r.get('error') or 'desconocido'}"
            for title in section_vals:
                section_vals[title] = note

        # append new columns in defined order
        record["Email Validado"] = validated_email
        for _, title in SECTION_COLUMNS:
            record[title] = section_vals[title]
        record["Reporte Completo"] = full_report
        record["Reporte Cold Email"] = cold_email
        record["Reporte LinkedIn"] = linkedin_report

        out_records.append(record)

    # preserve original column order, then appended columns
    appended = ["Email Validado"] + [t for _, t in SECTION_COLUMNS] + [
        "Reporte Completo", "Reporte Cold Email", "Reporte LinkedIn",
    ]
    ordered_cols = list(original_columns) + [c for c in appended if c not in original_columns]
    df = pd.DataFrame(out_records)
    # ensure all columns exist & ordered
    for c in ordered_cols:
        if c not in df.columns:
            df[c] = ""
    df = df[ordered_cols]
    return df


def export_job(job_id: str, fmt: str) -> tuple[bytes, str, str]:
    """Return (file_bytes, download_filename, media_type)."""
    fmt = (fmt or "xlsx").lower().lstrip(".")
    with SyncSessionLocal() as db:
        job = db.get(BulkJob, job_id)
        if not job:
            raise KeyError("Job no encontrado")
        df = build_result_dataframe(job, db)
        base = os.path.splitext(job.name or job.filename)[0]

    download_name = f"corpo_osint_{base}.{fmt}"

    if fmt == "csv":
        buf = io.StringIO()
        df.to_csv(buf, index=False)
        return buf.getvalue().encode("utf-8-sig"), download_name, "text/csv"

    # default xlsx
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Resultados")
    return buf.getvalue(), download_name, (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
