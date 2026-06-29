# Vincire Intelligence — Backend

FastAPI + PostgreSQL para persistir el historial de análisis y ejecutar el pipeline OSINT real.

El pipeline completo (fases, helpers, utils, prompts) vive embebido en `pipeline/`. No
depende de ningún script fuera de esta carpeta.

python -m uvicorn main:app --reload --port 8000

## Instalación

```bash
cd "c:\Storage\DEV\CORPO OSINT\linkedin_ui\vincire-backend"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

## Configuración

Copia `.env.example` a `.env` y ajusta la URL de PostgreSQL:

```bash
cp .env.example .env
```

Ejemplo:

```env
DATABASE_URL=postgresql+asyncpg://vincire:vincire@localhost:5432/vincire
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
PORT=8000

# Claves requeridas por el pipeline OSINT
APIFY_TOKEN=...
GEMINI_API_KEY=...
SERPER_API_KEY=...
OPENROUTER_API_KEY=...
```

## Crear base de datos

Desde psql:

```sql
CREATE DATABASE vincire;
CREATE USER vincire WITH PASSWORD 'vincire';
GRANT ALL PRIVILEGES ON DATABASE vincire TO vincire;
```

## Ejecutar

```bash
uvicorn main:app --reload --port 8000
```

O:

```bash
python main.py
```

## Endpoints

- `POST /api/analyses` — guardar un análisis
- `GET /api/analyses?q=` — listar historial (búsqueda opcional)
- `GET /api/analyses/{id}` — obtener un análisis
- `DELETE /api/analyses/{id}` — eliminar un análisis
- `POST /api/pipeline/run` — iniciar el pipeline OSINT real (en hilo de fondo)
- `GET /api/pipeline/{run_id}/status` — estado y logs en vivo del pipeline
- `GET /api/pipeline/{run_id}/report` — reporte estructurado del pipeline
- `POST /api/pipeline/{run_id}/generate/cold-email` — reporte de ventas
- `POST /api/pipeline/{run_id}/generate/linkedin` — reporte social-selling LinkedIn

## Pipeline

El runner real está en `realtime_pipeline.py`. Cada ejecución corre en su propio hilo
con su event loop, reporta el progreso por fase y captura los logs en memoria para que
el frontend los muestre. Los artefactos intermedios de cada run se escriben en `.runs/<run_id>/`
(ignorado por git). El input acepta: `linkedinUrl` (obligatorio), `domain` (opcional),
`postsLimit`, `commentsLimit`, `numResults`, `skipScrape`.
