# CORPO OSINT

Plataforma de inteligencia OSINT para análisis de perfiles LinkedIn corporativos.

## Capturas

![Vista 1](docs/shot-1.png)
![Vista 2](docs/shot-2.png)
![Vista 3](docs/shot-3.png)
![Vista 4](docs/shot-4.png)

## Arquitectura

```
linkedin_ui/
├── vincire-backend/   FastAPI + PostgreSQL (API + sirve el frontend)
└── vincire-ui/        React + Vite (se compila dentro de vincire-backend/static/)
```

En producción, el backend sirve tanto la API (`/api/*`) como el frontend compilado (todo lo demás). Un solo servicio en Railway.

---

## Desarrollo local

### 1. Backend
```bash
cd vincire-backend
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux
pip install -r requirements.txt
playwright install chromium
cp .env.example .env            # edita el .env con tus valores
python -m uvicorn main:app --reload --port 8000
```

### 2. Frontend (dev con hot reload)
```bash
cd vincire-ui
npm install
npm run dev     # proxy a localhost:8000
```

---

## Deployment en Railway

### Paso 1 — Sube a GitHub
```bash
git init
git add .
git commit -m "initial commit"
git remote add origin https://github.com/TU_USUARIO/corpo-osint.git
git push -u origin main
```

### Paso 2 — Crea el proyecto en Railway
1. Ve a [railway.app](https://railway.app) → **New Project** → **Deploy from GitHub repo**
2. Selecciona tu repositorio
3. Railway detectará el `railway.toml` automáticamente

### Paso 3 — Añade PostgreSQL
1. En el proyecto Railway → **+ New** → **Database** → **PostgreSQL**
2. Railway inyecta `DATABASE_URL` automáticamente en el servicio

### Paso 4 — Variables de entorno en Railway
En **Settings → Variables** del servicio, añade:

| Variable | Valor |
|---|---|
| `APP_USERNAME` | tu usuario |
| `APP_PASSWORD_HASH` | hash bcrypt (genera con el comando del `.env.example`) |
| `JWT_SECRET` | cadena aleatoria ≥32 chars (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| `APIFY_TOKEN` | tu token de Apify |
| `GEMINI_API_KEY` | tu API key de Google Gemini |
| `SERPER_API_KEY` | tu API key de Serper |
| `OPENROUTER_API_KEY` | tu API key de OpenRouter |
| `CORS_ORIGINS` | `https://TU-DOMINIO.railway.app` |
| `PUBLIC_BASE_URL` | `https://TU-DOMINIO.railway.app` |

> `DATABASE_URL`, `PORT` y `RAILWAY_ENVIRONMENT` se inyectan automáticamente.

### Paso 5 — Deploy
Railway hace el build y deploy automáticamente al hacer push a `main`.

---

## Generar hash de contraseña
```bash
python -c "import bcrypt; pw=input('Contraseña: ').encode(); print(bcrypt.hashpw(pw, bcrypt.gensalt(12)).decode())"
```
