import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv
import httpx
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import Response, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy import select, desc, delete
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, field_validator

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

from database import engine, get_db
from models import Base, Analysis, BulkJob, UserSettings
from schemas import AnalysisCreate, AnalysisOut, BulkStartRequest, BulkRenameRequest, UserSettingsBase, UserSettingsOut
from auth import require_auth, login as auth_login

BULK_UPLOAD_DIR = Path(__file__).resolve().parent / '.bulk_uploads'
BULK_UPLOAD_DIR.mkdir(exist_ok=True)


def _analysis_dict(analysis):
    return {
        'id': analysis.id,
        'run_id': analysis.run_id,
        'timestamp': analysis.timestamp,
        'linkedin_url': analysis.linkedin_url,
        'domain': analysis.domain,
        'person': analysis.person,
        'sections': analysis.sections,
        'cold_email_report': analysis.cold_email_report,
        'linkedin_report': analysis.linkedin_report,
        'metadata': analysis.report_meta,
        'sector': analysis.sector,
        'role_function': analysis.role_function,
        'seniority': analysis.seniority,
        'logs': analysis.logs,
        'has_apify_raw': analysis.apify_raw is not None,
    }


def parse_cors():
    raw = os.getenv('CORS_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173')
    return [o.strip() for o in raw.split(',') if o.strip()]


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Resume any bulk jobs that were interrupted by a crash/restart.
    try:
        from bulk_processor import bulk_runner
        resumed = bulk_runner.resume_interrupted()
        if resumed:
            print(f'[bulk] Reanudando {len(resumed)} job(s) interrumpido(s): {resumed}')
    except Exception as exc:  # noqa: BLE001
        print(f'[bulk] No se pudieron reanudar jobs: {exc}')
    yield
    await engine.dispose()


app = FastAPI(title='Vincire Intelligence API', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy'] = 'geolocation=(), microphone=(), camera=()'
        response.headers['Cache-Control'] = 'no-store'
        return response


app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors(),
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)


# ─── Auth ───

class LoginRequest(BaseModel):
    username: str
    password: str

    @field_validator('username', 'password', mode='before')
    @classmethod
    def no_empty(cls, v):
        if not isinstance(v, str) or not v.strip():
            raise ValueError('Campo requerido')
        return v


@app.post('/api/auth/login')
async def login_endpoint(payload: LoginRequest, request: Request):
    client_ip = request.headers.get('X-Forwarded-For', request.client.host if request.client else '0.0.0.0').split(',')[0].strip()
    return auth_login(payload.username, payload.password, client_ip)


# ─── Analyses CRUD ───

@app.post('/api/analyses', response_model=AnalysisOut)
async def create_analysis(payload: AnalysisCreate, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    analysis = Analysis(
        id=str(uuid.uuid4()),
        run_id=payload.run_id,
        linkedin_url=payload.linkedin_url,
        domain=payload.domain,
        person=payload.person.model_dump(),
        sections=payload.sections,
        cold_email_report=payload.cold_email_report,
        linkedin_report=payload.linkedin_report,
        report_meta=payload.metadata.model_dump(),
        sector=payload.sector,
        logs=payload.logs,
        apify_raw=payload.apify_raw if payload.apify_raw else None,
    )
    db.add(analysis)
    await db.commit()
    await db.refresh(analysis)
    return _analysis_dict(analysis)


@app.get('/api/analyses', response_model=List[AnalysisOut])
async def list_analyses(q: Optional[str] = None, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    stmt = select(Analysis).order_by(desc(Analysis.timestamp))
    result = await db.execute(stmt)
    rows = result.scalars().all()
    if q:
        q = q.lower()
        rows = [
            r for r in rows
            if q in r.domain.lower()
            or q in r.linkedin_url.lower()
            or (r.person and (q in (r.person.get('fullname') or '').lower() or q in (r.person.get('company') or '').lower() or q in (r.person.get('title') or '').lower()))
            or (r.report_meta and any(q in (t or '').lower() for t in (r.report_meta.get('tech_stack') or [])))
        ]
    return [_analysis_dict(r) for r in rows]


@app.get('/api/analyses/{analysis_id}', response_model=AnalysisOut)
async def get_analysis(analysis_id: str, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    result = await db.execute(select(Analysis).where(Analysis.id == analysis_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail='Análisis no encontrado')
    return _analysis_dict(row)


@app.get('/api/analyses/{analysis_id}/apify-raw')
async def get_apify_raw(analysis_id: str, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    result = await db.execute(select(Analysis).where(Analysis.id == analysis_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail='Análisis no encontrado')
    if not row.apify_raw:
        raise HTTPException(status_code=404, detail='Datos raw de Apify no disponibles para este análisis')
    return row.apify_raw


@app.delete('/api/analyses/{analysis_id}', status_code=204)
async def delete_analysis(analysis_id: str, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    await db.execute(delete(Analysis).where(Analysis.id == analysis_id))
    await db.commit()
    return None


@app.post('/api/analyses/{analysis_id}/find-email')
async def find_email(analysis_id: str, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    """
    Generate email combinations for the person in this analysis and validate
    via ZeroBounce. Saves the result to person.validated_email in the DB.
    """
    from email_finder import find_and_validate_email
    from sqlalchemy import update as sa_update

    result = await db.execute(select(Analysis).where(Analysis.id == analysis_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail='Análisis no encontrado')

    person = row.person or {}
    first_name = (person.get('firstName') or person.get('fullname', '').split()[0] if person.get('fullname') else '')
    last_name = person.get('lastName') or (' '.join(person.get('fullname', '').split()[1:]) if person.get('fullname') else '')
    domain = row.domain or ''
    # strip protocol/www if present
    import re as _re
    domain = _re.sub(r'^https?://', '', domain)
    domain = _re.sub(r'^www\.', '', domain).split('/')[0].strip()

    if not first_name or not domain:
        raise HTTPException(status_code=400, detail='Nombre o dominio insuficientes para generar combinaciones.')

    email_result = find_and_validate_email(first_name, last_name, domain)

    # persist into person dict
    new_person = dict(person)
    new_person['validated_email'] = email_result.get('email')
    new_person['email_finder_result'] = email_result

    await db.execute(
        sa_update(Analysis)
        .where(Analysis.id == analysis_id)
        .values(person=new_person)
    )
    await db.commit()

    return {
        'analysis_id': analysis_id,
        **email_result,
    }


@app.get('/api/zerobounce/credits')
async def zerobounce_credits(_auth: str = Depends(require_auth)):
    """Check remaining ZeroBounce credit balance."""
    from email_finder import get_zerobounce_credits
    return get_zerobounce_credits()


@app.get('/api/proxy/avatar')
async def proxy_avatar(url: str = Query(...)):
    """
    Server-side image proxy: fetches a LinkedIn profile picture and re-serves it.
    NOTE: this endpoint is intentionally unauthenticated because it is consumed
    directly by <img src> tags, which cannot send the Bearer token. It only
    re-serves image bytes from validated https URLs.
    - The end-user's IP is never exposed to LinkedIn's CDN.
    - Referrer and identifying headers are stripped.
    - No URL is logged; cache headers are set to reduce repeat fetches.
    """
    if not url.startswith('https://'):
        raise HTTPException(status_code=400, detail='URL inválida')
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=10) as client:
            resp = await client.get(
                url,
                headers={
                    'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)',
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Referer': '',
                    'Origin': '',
                },
            )
        if resp.status_code != 200:
            raise HTTPException(status_code=404, detail='Imagen no disponible')
        content_type = resp.headers.get('content-type', 'image/jpeg')
        return Response(
            content=resp.content,
            media_type=content_type,
            headers={
                'Cache-Control': 'public, max-age=86400',
                'X-Content-Type-Options': 'nosniff',
            },
        )
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail='No se pudo obtener la imagen')


@app.post('/api/admin/reclassify')
async def reclassify_all(db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    """Reclassify all stored analyses: sector, job, language, education."""
    from sector_classifier import classify_sector
    from job_normalizer import normalize_job
    from language_detector import detect_native_language, get_secondary_languages
    from degree_normalizer import extract_education_data
    from sqlalchemy import update as sa_update

    result = await db.execute(select(Analysis))
    analyses = result.scalars().all()

    updated = 0
    for a in analyses:
        person = a.person or {}
        title    = person.get('title', '') or ''
        headline = person.get('headline', '') or ''
        company  = person.get('company', '') or ''

        new_sector = classify_sector(
            title=title, headline=headline,
            company=company, about='', company_profile='',
        )
        job = normalize_job(title or headline)

        raw = a.apify_raw or {}
        profile_items = raw.get('profile', [])
        raw_item = profile_items[0] if profile_items else {}
        basic = raw_item.get('basic_info', {})

        # picture + profile URL
        picture_url = person.get('picture_url') or basic.get('profile_picture_url', '') or ''
        profile_url = person.get('profile_url') or ''
        if not profile_url:
            pub_id = basic.get('public_identifier', '') or basic.get('profile_url', '')
            if pub_id and pub_id.startswith('http'):
                profile_url = pub_id
            elif pub_id:
                profile_url = f'https://www.linkedin.com/in/{pub_id}'
            else:
                profile_url = a.linkedin_url or ''

        # language
        lang_result = detect_native_language(raw_item)
        secondary_langs = get_secondary_languages(raw_item)

        # education
        edu_data = extract_education_data(raw_item)
        schools = list(dict.fromkeys(e['school'] for e in edu_data if e['school']))
        canonical_fields = list(dict.fromkeys(e['canonical_field'] for e in edu_data if e['canonical_field']))

        domain = a.domain or ''
        company_website = person.get('company_website') or (f'https://{domain}' if domain else '')

        new_person = dict(person)
        new_person.update({
            'picture_url': picture_url,
            'profile_url': profile_url,
            'native_language': lang_result['native_language'],
            'secondary_languages': secondary_langs,
            'schools': schools,
            'canonical_fields': canonical_fields,
            'company_website': company_website,
        })

        await db.execute(
            sa_update(Analysis)
            .where(Analysis.id == a.id)
            .values(
                sector=new_sector,
                role_function=job['role_function'],
                seniority=job['seniority'],
                person=new_person,
            )
        )
        updated += 1

    await db.commit()
    return {'updated': updated, 'message': f'{updated} análisis reclasificados correctamente.'}


# ─── Pipeline bridge (real OSINT pipeline) ───

from datetime import timedelta
from realtime_pipeline import pipeline_runs


@app.get('/api/pipeline/check-cache')
async def check_pipeline_cache(
    linkedin_url: str,
    db: AsyncSession = Depends(get_db),
    _auth: str = Depends(require_auth),
):
    """Return a cached analysis if one exists for this URL in the last 72 hours."""
    from sqlalchemy import func as sqlfunc
    import datetime as dt
    cutoff = dt.datetime.now(dt.timezone.utc) - timedelta(hours=72)
    stmt = (
        select(Analysis)
        .where(Analysis.linkedin_url == linkedin_url)
        .where(Analysis.timestamp >= cutoff)
        .order_by(desc(Analysis.timestamp))
        .limit(1)
    )
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row:
        return {'cached': True, 'analysis': _analysis_dict(row)}
    return {'cached': False, 'analysis': None}


@app.post('/api/pipeline/run')
async def run_pipeline(input: dict, _auth: str = Depends(require_auth)):
    run_id = pipeline_runs.start(input)
    return {'run_id': run_id}


@app.get('/api/pipeline/{run_id}/status')
async def pipeline_status(run_id: str, _auth: str = Depends(require_auth)):
    try:
        return pipeline_runs.status(run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail='Run no encontrado')


@app.get('/api/pipeline/{run_id}/report')
async def pipeline_report(run_id: str, _auth: str = Depends(require_auth)):
    try:
        return pipeline_runs.report(run_id)
    except KeyError:
        raise HTTPException(status_code=425, detail='Reporte aún no disponible')


@app.post('/api/pipeline/{run_id}/generate/cold-email')
async def generate_cold_email(run_id: str, _auth: str = Depends(require_auth)):
    return pipeline_runs.generate_cold_email(run_id)


@app.post('/api/pipeline/{run_id}/generate/linkedin')
async def generate_linkedin(run_id: str, _auth: str = Depends(require_auth)):
    return pipeline_runs.generate_linkedin(run_id)


@app.get('/api/pipeline/{run_id}/apify-raw')
async def pipeline_apify_raw(run_id: str, _auth: str = Depends(require_auth)):
    try:
        raw = pipeline_runs.apify_raw(run_id)
        return raw if raw else {}
    except KeyError:
        raise HTTPException(status_code=404, detail='Run no encontrado')


# ─── Bulk processing ───

import datetime as _dt


def _bulk_job_dict(job: BulkJob, include_rows: bool = True):
    rows = job.rows or []
    # ETA estimation from completed-row durations
    durations = [r.get('duration') for r in rows if r.get('duration') and r.get('status') == 'completed']
    avg = (sum(durations) / len(durations)) if durations else None
    remaining = sum(1 for r in rows if r.get('status') in ('pending', 'running'))
    eta_seconds = round(avg * remaining) if (avg and remaining) else None

    data = {
        'id': job.id,
        'filename': job.filename,
        'name': job.name or job.filename,
        'email_sent': bool(job.email_sent),
        'file_ext': job.file_ext,
        'created_at': job.created_at,
        'started_at': job.started_at,
        'finished_at': job.finished_at,
        'status': job.status,
        'total_rows': job.total_rows or 0,
        'completed_rows': job.completed_rows or 0,
        'failed_rows': job.failed_rows or 0,
        'skipped_rows': sum(1 for r in rows if r.get('status') == 'skipped'),
        'linkedin_column': job.linkedin_column,
        'website_column': job.website_column,
        'config': job.config,
        'original_columns': job.original_columns,
        'eta_seconds': eta_seconds,
        'avg_row_seconds': round(avg, 1) if avg else None,
        'error': job.error,
    }
    if include_rows:
        data['rows'] = rows
    return data


@app.post('/api/bulk/detect')
async def bulk_detect(file: UploadFile = File(...), _auth: str = Depends(require_auth)):
    from bulk_columns import load_dataframe, detect_columns
    filename = file.filename or 'archivo'
    ext = os.path.splitext(filename)[1].lower().lstrip('.')
    if ext not in ('xlsx', 'xls', 'csv'):
        raise HTTPException(status_code=400, detail='Formato no soportado. Usa .xlsx o .csv')
    content = await file.read()
    try:
        df = load_dataframe(content, ext)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f'No se pudo leer el archivo: {exc}')

    detection = detect_columns(df)

    upload_id = str(uuid.uuid4())
    stored_ext = 'xlsx' if ext == 'xls' else ext
    (BULK_UPLOAD_DIR / f'{upload_id}.{stored_ext}').write_bytes(content)

    return {
        'upload_id': upload_id,
        'filename': filename,
        'file_ext': stored_ext,
        **detection,
    }


@app.post('/api/bulk/start')
async def bulk_start(req: BulkStartRequest, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    from bulk_columns import load_dataframe, build_rows
    from bulk_processor import bulk_runner

    src = BULK_UPLOAD_DIR / f'{req.upload_id}.{req.file_ext}'
    if not src.exists():
        raise HTTPException(status_code=404, detail='Archivo subido no encontrado. Vuelve a subirlo.')

    df = load_dataframe(src.read_bytes(), req.file_ext)
    if req.linkedin_column not in df.columns:
        raise HTTPException(status_code=400, detail='La columna de LinkedIn seleccionada no existe.')
    website_column = req.website_column if (req.website_column and req.website_column in df.columns) else None

    rows = build_rows(df, req.linkedin_column, website_column)

    job = BulkJob(
        id=str(uuid.uuid4()),
        filename=req.filename,
        name=req.filename,
        file_ext=req.file_ext,
        status='pending',
        total_rows=len(rows),
        completed_rows=0,
        failed_rows=0,
        linkedin_column=req.linkedin_column,
        website_column=website_column,
        config=req.config.model_dump(),
        original_columns=list(df.columns),
        rows=rows,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    bulk_runner.enqueue(job.id)
    return _bulk_job_dict(job, include_rows=False)


@app.get('/api/bulk/jobs')
async def bulk_list(db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    result = await db.execute(select(BulkJob).order_by(desc(BulkJob.created_at)))
    rows = result.scalars().all()
    return [_bulk_job_dict(j, include_rows=False) for j in rows]


@app.get('/api/bulk/jobs/{job_id}')
async def bulk_detail(job_id: str, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    job = await db.get(BulkJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail='Job no encontrado')
    return _bulk_job_dict(job, include_rows=True)


@app.get('/api/bulk/jobs/{job_id}/logs')
async def bulk_live_logs(job_id: str, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    """Return live logs + phases for the row currently being processed."""
    job = await db.get(BulkJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail='Job no encontrado')
    # find the row currently running and extract its run_id
    active_row = next((r for r in (job.rows or []) if r.get('status') == 'running'), None)
    run_id = active_row.get('run_id') if active_row else None
    if not run_id:
        return {'run_id': None, 'logs': [], 'phases': [], 'current_phase': None, 'status': 'idle', 'row_index': None}
    try:
        state = pipeline_runs.status(run_id)
        return {
            'run_id': run_id,
            'logs': state.get('logs', []),
            'phases': state.get('phases', []),
            'current_phase': state.get('current_phase'),
            'status': state.get('status', 'running'),
            'row_index': active_row.get('index'),
        }
    except KeyError:
        return {'run_id': run_id, 'logs': [], 'phases': [], 'current_phase': None, 'status': 'idle', 'row_index': None}


@app.patch('/api/bulk/jobs/{job_id}')
async def bulk_rename(job_id: str, req: BulkRenameRequest, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    job = await db.get(BulkJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail='Job no encontrado')
    new_name = (req.name or '').strip()
    if not new_name:
        raise HTTPException(status_code=400, detail='El nombre no puede estar vacío')
    job.name = new_name
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return _bulk_job_dict(job, include_rows=False)


@app.delete('/api/bulk/jobs/{job_id}', status_code=204)
async def bulk_delete(job_id: str, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    await db.execute(delete(BulkJob).where(BulkJob.id == job_id))
    await db.commit()
    return None


# ─── User settings ───

@app.get('/api/settings', response_model=UserSettingsOut)
async def get_settings(db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    settings = await db.get(UserSettings, 'default')
    if not settings:
        settings = UserSettings(id='default')
        db.add(settings)
        await db.commit()
        await db.refresh(settings)
    return settings


@app.put('/api/settings', response_model=UserSettingsOut)
async def update_settings(payload: UserSettingsBase, db: AsyncSession = Depends(get_db), _auth: str = Depends(require_auth)):
    settings = await db.get(UserSettings, 'default')
    if not settings:
        settings = UserSettings(id='default')
        db.add(settings)
    for field, value in payload.model_dump().items():
        setattr(settings, field, value)
    await db.commit()
    await db.refresh(settings)
    return settings


@app.get('/api/bulk/jobs/{job_id}/download')
async def bulk_download(job_id: str, format: str = 'xlsx', _auth: str = Depends(require_auth)):
    from bulk_export import export_job
    try:
        data, download_name, media_type = export_job(job_id, format)
    except KeyError:
        raise HTTPException(status_code=404, detail='Job no encontrado')
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f'No se pudo generar el archivo: {exc}')
    headers = {'Content-Disposition': f'attachment; filename="{download_name}"'}
    return Response(content=data, media_type=media_type, headers=headers)


# ─── Serve Vite SPA (must be last — catches all non-API routes) ───

_STATIC_DIR = Path(__file__).resolve().parent / 'static'

if _STATIC_DIR.exists():
    app.mount('/assets', StaticFiles(directory=str(_STATIC_DIR / 'assets')), name='assets')

    @app.get('/{full_path:path}', include_in_schema=False)
    async def spa_fallback(full_path: str):
        index = _STATIC_DIR / 'index.html'
        if index.exists():
            return FileResponse(str(index))
        return Response('Frontend not built', status_code=503)


if __name__ == '__main__':
    import uvicorn
    port = int(os.getenv('PORT', '8080'))
    is_dev = os.getenv('RAILWAY_ENVIRONMENT') is None
    uvicorn.run('main:app', host='0.0.0.0', port=port, reload=is_dev)
