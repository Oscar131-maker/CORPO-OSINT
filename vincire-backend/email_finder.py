"""
email_finder.py — Email combination generator + ZeroBounce validation.

Strategy:
  1. Generate candidate emails from the 12 patterns (ordered by hit-rate from real data).
  2. Validate each via ZeroBounce validate() until a "valid" status is found.
  3. Return the validated email, pattern used, ZeroBounce status, and credit/cost info.

Environment variable required:
  ZEROBOUNCE_API_KEY  — your ZeroBounce API key
"""

import os
import re
import unicodedata
import logging
from typing import Optional

log = logging.getLogger("email_finder")

try:
    from zerobouncesdk import ZeroBounce, ZBException
    _ZB_AVAILABLE = True
except ImportError:
    _ZB_AVAILABLE = False
    log.warning("zerobouncesdk not installed — email validation disabled")


# ── Text normalisation helpers ─────────────────────────────────────────────────

def _ascii(text: str) -> str:
    """Convert accented/unicode chars to closest ASCII equivalent."""
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _slug(text: str) -> str:
    """Lowercase ASCII, remove anything that's not a-z or digit."""
    return re.sub(r"[^a-z0-9]", "", _ascii(text).lower())


def _split_name(full_first: str, full_last: str):
    """
    Return (first, last, first_initial, last_initial, first_slug, last_slug,
            last_parts) where last_parts is the list of words in the last name
    (useful for compound surnames like 'García López' → ['garcia', 'lopez']).
    """
    first = _slug(full_first.split()[0]) if full_first.strip() else ""
    raw_last_parts = [_slug(p) for p in full_last.strip().split() if p.strip()]
    last = raw_last_parts[0] if raw_last_parts else ""
    full_last_slug = "".join(raw_last_parts)
    first_initial = first[:1]
    last_initial = last[:1]
    return first, last, full_last_slug, first_initial, last_initial, raw_last_parts


def generate_combinations(first_name: str, last_name: str, domain: str) -> list[dict]:
    """
    Return ordered list of {email, pattern} dicts, highest hit-rate first.
    Patterns based on empirical analysis of LATAM corporate email formats.
    """
    first, last, full_last, fi, li, last_parts = _split_name(first_name, last_name)

    if not first or not domain:
        return []

    candidates = []

    def add(email: str, pattern: str):
        e = email.strip().lower()
        if e and "@" in e and not any(c["email"] == e for c in candidates):
            candidates.append({"email": e, "pattern": pattern})

    # 1. nombre                        vanessa@           28.5%
    add(f"{first}@{domain}", "nombre")

    # 2. inicial+apellido completo      elopez@            16.6%
    add(f"{fi}{full_last}@{domain}", "inicial+apellido")

    # 3. inicial+1er apellido           agonzalez@         13.7%
    if last and last != full_last:
        add(f"{fi}{last}@{domain}", "inicial+1er_apellido")

    # 4. nombre.apellido                betania.carmona@   11.7%
    add(f"{first}.{full_last}@{domain}", "nombre.apellido")

    # 5. nombre.1er apellido            gisella.perez@      7.6%
    if last and last != full_last:
        add(f"{first}.{last}@{domain}", "nombre.1er_apellido")

    # 6. nombreapellido (juntos)        nicolegatica@       7.8%
    add(f"{first}{full_last}@{domain}", "nombreapellido")

    # 7. inicial+variante apellido (todos los apellidos concatenados si son varios)
    #    e.g. mtlarenas@ for "María Teresa Lara Arenas"
    if len(last_parts) >= 2:
        concat = "".join(last_parts)
        add(f"{fi}{concat}@{domain}", "inicial+apellidos_concat")

    # 8. nombre+apellido exactos        danielachoperena@   3.1%
    if last != full_last:
        add(f"{first}{last}@{domain}", "nombre+1er_apellido")

    # 9. dos iniciales                  gp@                 1.4%
    if fi and li:
        add(f"{fi}{li}@{domain}", "dos_iniciales")

    # 10. nombre+inicial apellido       luisg@              0.8%
    if li:
        add(f"{first}{li}@{domain}", "nombre+inicial_apellido")

    # 11. solo apellido                 malizia@            0.8%
    add(f"{full_last}@{domain}", "solo_apellido")
    if last and last != full_last:
        add(f"{last}@{domain}", "solo_1er_apellido")

    # 12. inicial.apellido              l.tavares@          0.6%
    add(f"{fi}.{full_last}@{domain}", "inicial.apellido")
    if last and last != full_last:
        add(f"{fi}.{last}@{domain}", "inicial.1er_apellido")

    return candidates


# ── ZeroBounce validation ──────────────────────────────────────────────────────

def _status_str(value) -> str:
    """
    Normalise a ZeroBounce status/sub_status to a lowercase string.
    Newer zerobouncesdk versions return Enum members (ZBValidateStatus /
    ZBValidateSubStatus) instead of plain strings, so we must read .value.
    Handles enums, plain strings, and None safely.
    """
    if value is None:
        return ""
    value = getattr(value, "value", value)  # Enum -> its string value
    return str(value).strip().lower()


VALID_STATUSES = {"valid"}
INVALID_STATUSES = {"invalid", "disposable", "abuse", "do_not_mail", "spam_trap"}
COST_PER_CREDIT = 0.006  # approximate USD per credit at standard plan


def _get_zb() -> Optional["ZeroBounce"]:
    if not _ZB_AVAILABLE:
        return None
    api_key = os.getenv("ZEROBOUNCE_API_KEY", "")
    if not api_key:
        log.warning("ZEROBOUNCE_API_KEY not set — skipping validation")
        return None
    return ZeroBounce(api_key)


def find_and_validate_email(
    first_name: str,
    last_name: str,
    domain: str,
    stop_on_valid: bool = True,
) -> dict:
    """
    Try each combination in order. Validate via ZeroBounce.
    Returns:
        {
          "email": str | None,
          "pattern": str | None,
          "status": str,          # zerobounce status of winning email
          "sub_status": str,
          "credits_used": int,
          "estimated_cost_usd": float,
          "tried": int,
          "combinations_tried": list[{email, pattern, zb_status}],
          "error": str | None,
        }
    """
    result = {
        "email": None,
        "pattern": None,
        "status": "not_validated",
        "sub_status": "",
        "credits_used": 0,
        "estimated_cost_usd": 0.0,
        "tried": 0,
        "combinations_tried": [],
        "error": None,
    }

    zb = _get_zb()
    candidates = generate_combinations(first_name, last_name, domain)

    if not candidates:
        result["error"] = "No se pudieNonen generar combinaciones: verifica nombre y dominio."
        return result_status_str
_status_str()
    if zb is None:
        result["error"] = "ZeroBounce no disponible (API key ausente o paquete no instalado)."
        result["combinations_tried"] = candidates
        return result

    for candidate in candidates:
        email = candidate["email"]
        pattern = candidate["pattern"]
        result["tried"] += 1
        try:
            resp = zb.validate(email, "")
            zb_status = (resp.status or "").lower()
            sub_status = resp.sub_status or ""
            result["credits_used"] += 1
            result["estimated_cost_usd"] = round(result["credits_used"] * COST_PER_CREDIT, 4)
            result["combinations_tried"].append({
                "email": email,
                "pattern": pattern,
                "zb_status": zb_status,
                "sub_status": sub_status,
            })
            log.info(f"[email_finder] {email} → {zb_status} ({sub_status})")

            if zb_status in VALID_STATUSES:
                result["email"] = email
                result["pattern"] = pattern
                result["status"] = zb_status
                result["sub_status"] = sub_status
                if stop_on_valid:
                    break

        except Exception as exc:
            log.warning(f"[email_finder] ZeroBounce error for {email}: {exc}")
            result["combinations_tried"].append({
                "email": email,
                "pattern": pattern,
                "zb_status": "error",
                "sub_status": str(exc),
            })

    if not result["email"]:
        result["status"] = "not_found"

    return result


def get_zerobounce_credits() -> dict:
    """Return current ZeroBounce credit balance."""
    zb = _get_zb()
    if zb is None:
        return {"credits": None, "error": "API key no configurada"}
    try:
        resp = zb.get_credits()
        return {"credits": resp.credits if hasattr(resp, "credits") else str(resp), "error": None}
    except Exception as exc:
        return {"credits": None, "error": str(exc)}
