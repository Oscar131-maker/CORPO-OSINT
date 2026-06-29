"""
email_service.py — Transactional email via Resend (https://resend.com).

Env vars (set in .env):
    RESEND_API_KEY   — your Resend API key (required to actually send)
    RESEND_FROM      — verified sender, e.g. "Vincire <notificaciones@tudominio.com>"
                       (defaults to Resend's onboarding sandbox sender)
    PUBLIC_BASE_URL  — base URL used to build download links (default http://localhost:8000)

If RESEND_API_KEY is missing the send is skipped and logged (safe no-op), so the
rest of the bulk pipeline keeps working without email configured.
"""

import os
import httpx

RESEND_API_URL = "https://api.resend.com/emails"


def _cfg():
    return {
        "api_key": os.getenv("RESEND_API_KEY", "").strip(),
        "from_addr": os.getenv("RESEND_FROM", "Vincire <onboarding@resend.dev>").strip(),
        "base_url": os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/"),
    }


def build_download_links(job_id: str, base_url: str) -> dict:
    return {
        "xlsx": f"{base_url}/api/bulk/jobs/{job_id}/download?format=xlsx",
        "csv": f"{base_url}/api/bulk/jobs/{job_id}/download?format=csv",
    }


def _render_html(display_name: str, job: dict, links: dict) -> str:
    completed = job.get("completed_rows", 0)
    failed = job.get("failed_rows", 0)
    total = job.get("total_rows", 0)
    return f"""\
<!doctype html>
<html>
  <body style="margin:0;background:#0A0D12;font-family:Inter,Arial,sans-serif;color:#F0F4FF;padding:32px;">
    <div style="max-width:520px;margin:0 auto;background:#111620;border:1px solid rgba(255,255,255,0.08);border-radius:14px;padding:32px;">
      <div style="font-weight:800;letter-spacing:0.08em;color:#00E5C3;font-size:18px;">VINCIRE</div>
      <div style="color:#5A6478;font-size:12px;margin-bottom:24px;">Intelligence</div>
      <h1 style="font-size:20px;margin:0 0 8px;">Tu análisis en bulk ha finalizado</h1>
      <p style="color:#C5CFE4;font-size:14px;line-height:1.6;margin:0 0 20px;">
        El proceso <strong style="color:#fff;">{display_name}</strong> ha terminado.
        {completed} de {total} filas completadas{f", {failed} con errores" if failed else ""}.
      </p>
      <div style="margin:24px 0;">
        <a href="{links['xlsx']}" style="display:inline-block;background:#00E5C3;color:#0A0D12;font-weight:700;text-decoration:none;padding:12px 20px;border-radius:8px;margin-right:10px;">Descargar .xlsx</a>
        <a href="{links['csv']}" style="display:inline-block;background:#1C2333;color:#F0F4FF;font-weight:700;text-decoration:none;padding:12px 20px;border-radius:8px;border:1px solid rgba(255,255,255,0.1);">Descargar .csv</a>
      </div>
      <p style="color:#5A6478;font-size:12px;line-height:1.6;margin-top:24px;">
        Si los botones no funcionan, copia estos enlaces:<br>
        XLSX: {links['xlsx']}<br>
        CSV: {links['csv']}
      </p>
    </div>
  </body>
</html>"""


def send_bulk_complete_email(to_email: str, display_name: str, job: dict) -> bool:
    """Send the completion email. Returns True if dispatched, False if skipped/failed."""
    cfg = _cfg()
    if not to_email:
        print("[email] Sin destinatario (settings.email vacío); se omite el envío.")
        return False
    if not cfg["api_key"]:
        print("[email] RESEND_API_KEY no configurada; se omite el envío (no-op).")
        return False

    links = build_download_links(job["id"], cfg["base_url"])
    html = _render_html(display_name, job, links)
    payload = {
        "from": cfg["from_addr"],
        "to": [to_email],
        "subject": f"✅ Bulk completado: {display_name}",
        "html": html,
    }
    try:
        resp = httpx.post(
            RESEND_API_URL,
            headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"},
            json=payload,
            timeout=20,
        )
        if resp.status_code >= 300:
            print(f"[email] Resend devolvió {resp.status_code}: {resp.text}")
            return False
        print(f"[email] Notificación enviada a {to_email} (job {job['id']})")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[email] Error enviando con Resend: {exc}")
        return False
