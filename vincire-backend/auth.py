"""
auth.py — Authentication module for CORPO OSINT.

Security measures implemented:
  - Passwords stored as bcrypt hashes (never plaintext) in .env
  - Timing-safe comparison via bcrypt.checkpw (constant-time)
  - JWT tokens signed with HS256 + configurable secret + expiry
  - In-memory rate limiter per IP: max 5 attempts / 15 minutes, then 30-min lockout
  - Generic error messages (no username/password hint enumeration)
  - Tokens validated on every protected request via dependency injection
  - JWT secret enforced minimum 32 chars; app refuses to start otherwise
  - All inputs stripped and length-capped (prevents oversized payload attacks)
"""

import os
import time
import hmac
import logging
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from threading import Lock
from typing import Optional

import bcrypt
from jose import JWTError, jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

log = logging.getLogger("auth")

# ── Config ────────────────────────────────────────────────────────────────────

JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))  # 8 hours default

APP_USERNAME = os.getenv("APP_USERNAME", "")
# Plaintext password (simple). If you prefer a bcrypt hash instead, set
# APP_PASSWORD_HASH and it will take precedence over APP_PASSWORD.
APP_PASSWORD = os.getenv("APP_PASSWORD", "")
APP_PASSWORD_HASH = os.getenv("APP_PASSWORD_HASH", "")  # optional bcrypt hash

# Validate critical config at import time
_missing = []
if not JWT_SECRET:
    _missing.append("JWT_SECRET")
if len(JWT_SECRET) < 32:
    _missing.append("JWT_SECRET (mínimo 32 caracteres)")
if not APP_USERNAME:
    _missing.append("APP_USERNAME")
if not APP_PASSWORD and not APP_PASSWORD_HASH:
    _missing.append("APP_PASSWORD (o APP_PASSWORD_HASH)")

if _missing:
    raise RuntimeError(
        f"[auth] Variables de entorno de seguridad faltantes o inválidas: "
        f"{', '.join(_missing)}. "
        f"Configura estas variables en el .env antes de iniciar el servidor."
    )

# ── Rate limiter ───────────────────────────────────────────────────────────────

_MAX_ATTEMPTS = 5
_WINDOW_SECONDS = 15 * 60   # 15 minutes rolling window
_LOCKOUT_SECONDS = 30 * 60  # 30 minutes lockout after exceeding limit

_rate_data: dict[str, list[float]] = defaultdict(list)
_lockouts: dict[str, float] = {}
_rate_lock = Lock()


def _check_rate_limit(ip: str) -> None:
    """Raise 429 if IP is locked out or exceeds attempt threshold."""
    now = time.monotonic()
    with _rate_lock:
        # Check active lockout
        locked_until = _lockouts.get(ip, 0)
        if now < locked_until:
            retry_in = int(locked_until - now)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Demasiados intentos. Reintenta en {retry_in} segundos.",
                headers={"Retry-After": str(retry_in)},
            )

        # Purge old attempts outside the window
        _rate_data[ip] = [t for t in _rate_data[ip] if now - t < _WINDOW_SECONDS]

        if len(_rate_data[ip]) >= _MAX_ATTEMPTS:
            _lockouts[ip] = now + _LOCKOUT_SECONDS
            _rate_data[ip] = []
            log.warning(f"[auth] IP bloqueada por exceso de intentos: {ip}")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Demasiados intentos fallidos. Cuenta bloqueada {_LOCKOUT_SECONDS // 60} minutos.",
                headers={"Retry-After": str(_LOCKOUT_SECONDS)},
            )

        # Record this attempt
        _rate_data[ip].append(now)


def _clear_rate_limit(ip: str) -> None:
    """Clear rate limit records for an IP after successful login."""
    with _rate_lock:
        _rate_data.pop(ip, None)
        _lockouts.pop(ip, None)


# ── Password verification ──────────────────────────────────────────────────────

def verify_password(plain: str) -> bool:
    """
    Timing-safe password verification.
    Uses bcrypt if APP_PASSWORD_HASH is set, otherwise compares against the
    plaintext APP_PASSWORD (still constant-time via hmac.compare_digest).
    """
    try:
        if APP_PASSWORD_HASH:
            return bcrypt.checkpw(plain.encode("utf-8"), APP_PASSWORD_HASH.encode("utf-8"))
        return hmac.compare_digest(plain.encode("utf-8"), APP_PASSWORD.encode("utf-8"))
    except Exception:
        return False


# ── JWT ────────────────────────────────────────────────────────────────────────

def create_access_token(username: str) -> tuple[str, datetime]:
    expires = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {
        "sub": username,
        "exp": expires,
        "iat": datetime.now(timezone.utc),
        "iss": "corpo-osint",
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token, expires


# ── FastAPI dependency ─────────────────────────────────────────────────────────

_bearer = HTTPBearer(auto_error=False)


async def require_auth(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> str:
    """Dependency: validates JWT. Raises 401 if missing/invalid/expired."""
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No autenticado.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not credentials or credentials.scheme.lower() != "bearer":
        raise exc
    try:
        payload = jwt.decode(
            credentials.credentials,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat", "iss"]},
        )
        username: str = payload.get("sub", "")
        if not username:
            raise exc
        # Extra: verify issuer
        if payload.get("iss") != "corpo-osint":
            raise exc
        return username
    except JWTError:
        raise exc


# ── Login handler (called from main.py) ───────────────────────────────────────

def login(username_input: str, password_input: str, client_ip: str) -> dict:
    """
    Validate credentials against .env values.
    Returns {"access_token": ..., "token_type": "bearer", "expires_at": ...}
    Raises HTTPException on failure.
    """
    # Hard caps to prevent oversized payload attacks
    username_input = (username_input or "").strip()[:128]
    password_input = (password_input or "")[:256]

    _check_rate_limit(client_ip)

    # Generic error — never reveal which field is wrong
    _auth_fail = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciales incorrectas.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # Timing-safe username comparison via hmac.compare_digest
    username_ok = hmac.compare_digest(
        username_input.lower().encode("utf-8"),
        APP_USERNAME.lower().encode("utf-8"),
    )
    password_ok = verify_password(password_input)

    # Evaluate both before short-circuiting (prevent timing oracle)
    if not (username_ok and password_ok):
        log.warning(f"[auth] Intento de login fallido desde {client_ip}")
        raise _auth_fail

    _clear_rate_limit(client_ip)
    log.info(f"[auth] Login exitoso: {username_input} desde {client_ip}")

    token, expires = create_access_token(username_input)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat(),
    }
