# cache-bust: 20260629-2
# ─── Stage 1: Build frontend ───────────────────────────────────────────────
FROM node:20-slim AS frontend-build

WORKDIR /app/vincire-ui
COPY vincire-ui/package*.json ./
RUN npm ci
COPY vincire-ui/ ./
RUN npm run build


# ─── Stage 2: Backend runtime ──────────────────────────────────────────────
FROM python:3.12-slim

# System deps for Playwright/Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget curl gnupg ca-certificates \
    libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 \
    libcups2 libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 \
    libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 \
    libasound2 libxshmfence1 fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps
COPY vincire-backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright Chromium (no extra system deps needed, already installed above)
RUN python -m playwright install chromium

# Copy backend source
COPY vincire-backend/ ./

# Copy built frontend into backend/static
COPY --from=frontend-build /app/vincire-backend/static ./static

EXPOSE 8080

# Bind to 0.0.0.0 (IPv4). Railway's edge proxy AND its healthcheck both reach the
# container over IPv4, so this passes the healthcheck and serves public traffic.
# NOTE: binding to "::" failed Railway's healthcheck here because the container
# treats it as IPv6-only (bindv6only), leaving the IPv4 healthcheck unanswered.
# IMPORTANT: the Railway "Public Networking" target port MUST match the port the
# app listens on ($PORT, default 8080).
CMD ["sh", "-c", "python -m uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}"]
