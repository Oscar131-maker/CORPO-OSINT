# Vincire Intelligence — Frontend

Aplicación React para orquestar y visualizar el pipeline OSINT de prospección B2B.

## Estructura

- `src/App.jsx` — estado global, navegación y polling del pipeline
- `src/api.js` — cliente API hacia el backend FastAPI
- `src/store.js` — persistencia en PostgreSQL a través del backend
- `src/utils.js` — utilidades de texto, fechas, descargas
- `src/components/` — paneles, cards, modales, log panel, sidebar
- `src/index.css` — sistema de diseño completo (tokens, layout, responsive, animaciones)

## Instalación

```bash
cd vincire-ui
npm install
npm run dev
```

Abre http://localhost:5173

## Requisitos previos

El frontend espera que el backend FastAPI esté corriendo en `http://localhost:8000`. El proxy de Vite redirige automáticamente cualquier ruta `/api/*` al backend.

Arranca primero el backend:

```bash
cd "../vincire-backend"
uvicorn main:app --reload --port 8000
```

Guía completa del backend en `../vincire-backend/README.md`.

## Endpoints del backend

```
POST /api/pipeline/run
GET  /api/pipeline/{run_id}/status
GET  /api/pipeline/{run_id}/report
POST /api/pipeline/{run_id}/generate/cold-email
POST /api/pipeline/{run_id}/generate/linkedin
POST /api/analyses
GET  /api/analyses?q=
GET  /api/analyses/{id}
DELETE /api/analyses/{id}
```

## Funcionalidades implementadas

- Three-panel layout con sidebar de historial y búsqueda
- Agrupación de contactos por dominio y modal de inteligencia de empresa
- Input panel con opciones avanzadas
- Pipeline running con stepper de 10 fases, scan-line animada y logs en tiempo real
- Results dashboard con 6 secciones de reporte, stat strip y modales de detalle
- Generación de reportes de cold email y LinkedIn
- Copiar texto limpio y descargar `.txt`
- Persistencia en PostgreSQL a través de FastAPI
- Responsive (desktop, tablet, mobile)
