"""
language_detector.py — Deterministic native language detection.

No LLM used. Algorithm:

1. PRIMARY_LOCALE from basic_info['primary_locale'] (e.g. 'es_ES', 'en_US').
   This is the language the user *chose* to write their LinkedIn profile in.
   Weight: 3 points.

2. COUNTRY_LANGUAGE: map the country of residence to its dominant language(s).
   If the profile language matches the country's dominant language → strongly
   confirms. If it doesn't → could be expat/international.
   Weight: 2 points per match.

3. EXPERIENCE_COUNTRIES: scan all experience location fields. Each past job
   location in a country maps to a language. Weighted by recency (most recent = 2,
   rest = 1). This detects "grew up in Spain but now in NY" cases.

4. EDUCATION_COUNTRIES: each school country maps to a language.
   Weight: 1 point per match.

5. TIEBREAKER: if still tied, prefer the profile locale language.

Returns:
    {
        "native_language": str,   # e.g. "Español"
        "native_language_code": str,  # e.g. "es"
        "confidence": float,      # 0.0–1.0
    }
"""

from __future__ import annotations
import re
from typing import Optional

# ─── Locale code → language name ─────────────────────────────────────────────
_LOCALE_TO_LANG: dict[str, str] = {
    "es": "Español",
    "en": "Inglés",
    "pt": "Portugués",
    "fr": "Francés",
    "de": "Alemán",
    "it": "Italiano",
    "nl": "Holandés",
    "pl": "Polaco",
    "ru": "Ruso",
    "zh": "Chino",
    "ja": "Japonés",
    "ko": "Coreano",
    "ar": "Árabe",
    "tr": "Turco",
    "sv": "Sueco",
    "da": "Danés",
    "fi": "Finlandés",
    "nb": "Noruego",
    "cs": "Checo",
    "ro": "Rumano",
    "hu": "Húngaro",
    "uk": "Ucraniano",
    "vi": "Vietnamita",
    "th": "Tailandés",
    "id": "Indonesio",
    "ms": "Malayo",
    "hi": "Hindi",
    "he": "Hebreo",
    "ca": "Catalán",
    "gl": "Gallego",
    "eu": "Euskera",
}

# ─── Country code → dominant language codes (ordered by prevalence) ──────────
_COUNTRY_TO_LANGS: dict[str, list[str]] = {
    # Spanish-speaking
    "ES": ["es"], "MX": ["es"], "CO": ["es"], "AR": ["es"], "CL": ["es"],
    "PE": ["es"], "VE": ["es"], "EC": ["es"], "GT": ["es"], "CU": ["es"],
    "BO": ["es"], "DO": ["es"], "HN": ["es"], "PY": ["es"], "SV": ["es"],
    "NI": ["es"], "CR": ["es"], "PA": ["es"], "UY": ["es"],
    # English-speaking
    "US": ["en"], "GB": ["en"], "CA": ["en", "fr"], "AU": ["en"],
    "NZ": ["en"], "IE": ["en"], "ZA": ["en"], "SG": ["en"],
    "IN": ["en", "hi"], "NG": ["en"], "PH": ["en"],
    # Portuguese
    "BR": ["pt"], "PT": ["pt"], "AO": ["pt"], "MZ": ["pt"],
    # French
    "FR": ["fr"], "BE": ["fr", "nl", "de"], "CH": ["fr", "de", "it"],
    "LU": ["fr", "de"], "MA": ["fr", "ar"], "DZ": ["ar", "fr"],
    "TN": ["ar", "fr"], "SN": ["fr"], "CI": ["fr"],
    # German
    "DE": ["de"], "AT": ["de"], "LI": ["de"],
    # Italian
    "IT": ["it"], "SM": ["it"],
    # Dutch
    "NL": ["nl"], "SR": ["nl"],
    # Russian/Slavic
    "RU": ["ru"], "UA": ["uk", "ru"], "BY": ["ru"], "KZ": ["ru"],
    "PL": ["pl"], "CZ": ["cs"], "SK": ["cs"], "RO": ["ro"],
    "HU": ["hu"], "BG": ["bg"],
    # Nordic
    "SE": ["sv"], "DK": ["da"], "NO": ["nb"], "FI": ["fi", "sv"],
    "IS": ["is"],
    # Asian
    "CN": ["zh"], "TW": ["zh"], "HK": ["zh"], "JP": ["ja"],
    "KR": ["ko"], "VN": ["vi"], "TH": ["th"], "ID": ["id"],
    "MY": ["ms"], "BD": ["bn"],
    # MENA
    "SA": ["ar"], "AE": ["ar"], "EG": ["ar"], "IQ": ["ar"],
    "JO": ["ar"], "KW": ["ar"], "LB": ["ar"], "QA": ["ar"],
    "IL": ["he"], "TR": ["tr"], "IR": ["fa"],
    # Other
    "GR": ["el"],
}

# Country name → country code (for text-based location parsing)
_COUNTRY_NAME_TO_CODE: dict[str, str] = {
    "spain": "ES", "españa": "ES", "mexico": "MX", "méxico": "MX",
    "colombia": "CO", "argentina": "AR", "chile": "CL", "peru": "PE",
    "perú": "PE", "venezuela": "VE", "ecuador": "EC", "guatemala": "GT",
    "cuba": "CU", "bolivia": "BO", "dominican": "DO", "honduras": "HN",
    "paraguay": "PY", "el salvador": "SV", "nicaragua": "NI",
    "costa rica": "CR", "panama": "PA", "panamá": "PA", "uruguay": "UY",
    "united states": "US", "usa": "US", "united kingdom": "GB", "uk": "GB",
    "canada": "CA", "australia": "AU", "new zealand": "NZ", "ireland": "IE",
    "south africa": "ZA", "singapore": "SG", "india": "IN", "nigeria": "NG",
    "philippines": "PH", "brazil": "BR", "brasil": "BR", "portugal": "PT",
    "france": "FR", "france": "FR", "belgium": "BE", "switzerland": "CH",
    "germany": "DE", "alemania": "DE", "austria": "AT", "italy": "IT",
    "italia": "IT", "netherlands": "NL", "russia": "RU", "ukraine": "UA",
    "poland": "PL", "czech": "CZ", "romania": "RO", "hungary": "HU",
    "sweden": "SE", "denmark": "DK", "norway": "NO", "finland": "FI",
    "china": "CN", "japan": "JP", "korea": "KR", "vietnam": "VN",
    "thailand": "TH", "indonesia": "ID", "malaysia": "MY",
    "saudi arabia": "SA", "united arab emirates": "AE", "uae": "AE",
    "egypt": "EG", "israel": "IL", "turkey": "TR", "turquía": "TR",
    "greece": "GR",
}


def _locale_to_lang_code(locale: str) -> Optional[str]:
    """Extract 2-letter language code from a locale string like 'es_ES' or 'en_US'."""
    if not locale:
        return None
    m = re.match(r'^([a-z]{2})', str(locale).lower())
    return m.group(1) if m else None


def _location_to_country_code(location_text: str) -> Optional[str]:
    """Heuristically extract country code from a location string."""
    if not location_text:
        return None
    low = location_text.lower()
    for name, code in _COUNTRY_NAME_TO_CODE.items():
        if name in low:
            return code
    return None


def _score_languages(profile_item: dict) -> dict[str, float]:
    """
    Build a score dict: {lang_code: score} for all signals.
    """
    scores: dict[str, float] = {}

    def add(lang_code: str, weight: float):
        scores[lang_code] = scores.get(lang_code, 0.0) + weight

    basic = profile_item.get("basic_info", {})

    # ── Signal 1: primary_locale — language the user *chose* to write their
    #    profile in. Strong structural signal; not easily faked. (weight 4)
    locale_code = _locale_to_lang_code(basic.get("primary_locale", ""))
    if locale_code and locale_code in _LOCALE_TO_LANG:
        add(locale_code, 4.0)

    # ── Signal 2: experience countries — weighted by recency.
    #    Most recent job = 3, second = 2, rest = 1.
    #    Rationale: where you have worked most of your life reveals native
    #    language better than where you live *today* (which may be expat).
    experiences = profile_item.get("experience", [])
    recency_weights = {0: 3.0, 1: 2.0}
    for idx, exp in enumerate(experiences):
        w = recency_weights.get(idx, 1.0)
        exp_loc = exp.get("location", "") or ""
        ec = _location_to_country_code(exp_loc)
        if ec and ec in _COUNTRY_TO_LANGS:
            for lang in _COUNTRY_TO_LANGS[ec]:
                add(lang, w * 0.7)

    # ── Signal 3: education countries — where you studied is typically in
    #    your native country. Each entry equally weighted. (weight 1.5 each)
    for edu in profile_item.get("education", []):
        school_text = edu.get("school", "") or ""
        ec = _location_to_country_code(school_text)
        if ec and ec in _COUNTRY_TO_LANGS:
            for lang in _COUNTRY_TO_LANGS[ec]:
                add(lang, 1.5)

    # ── Signal 4: current residence country — where you live now is a
    #    moderate signal; less reliable for expats. (weight 1.5)
    loc = basic.get("location", {})
    country_code = (loc.get("country_code") or "").upper()
    if not country_code:
        country_code = _location_to_country_code(
            loc.get("full", "") or loc.get("country", "")
        ) or ""
    if country_code in _COUNTRY_TO_LANGS:
        for lang in _COUNTRY_TO_LANGS[country_code]:
            add(lang, 1.5)

    # ── Signal 5: self-declared "native or bilingual" on LinkedIn.
    #    WEAK signal only — many users mark languages they are fluent in,
    #    not their actual native tongue (e.g. marking English as native
    #    to appear more professional). Used only as a tiebreaker. (weight 1)
    for lang_entry in profile_item.get("languages", []):
        proficiency = (lang_entry.get("proficiency") or "").lower()
        if "native" in proficiency or "bilingual" in proficiency:
            lang_name = (lang_entry.get("language") or "").lower()
            for code, name in _LOCALE_TO_LANG.items():
                if name.lower() == lang_name or code == lang_name[:2]:
                    add(code, 1.0)
                    break

    return scores


def detect_native_language(profile_item: dict) -> dict:
    """
    Detect the native language of a LinkedIn profile.

    Args:
        profile_item: single item from apify_raw['profile']

    Returns:
        {
            "native_language":      str,   # e.g. "Español"
            "native_language_code": str,   # e.g. "es"
            "confidence":           float, # 0.0–1.0
        }
    """
    if not profile_item:
        return {"native_language": "", "native_language_code": "", "confidence": 0.0}

    scores = _score_languages(profile_item)
    if not scores:
        return {"native_language": "", "native_language_code": "", "confidence": 0.0}

    total = sum(scores.values())
    best_code = max(scores, key=lambda c: scores[c])
    best_score = scores[best_code]
    confidence = round(best_score / total, 3) if total > 0 else 0.0

    return {
        "native_language": _LOCALE_TO_LANG.get(best_code, best_code),
        "native_language_code": best_code,
        "confidence": confidence,
    }


def get_secondary_languages(profile_item: dict) -> list[str]:
    """
    Return the list of secondary languages explicitly declared on the profile.
    Excludes native/bilingual entries (those are detected as native).
    If all declared languages are native, returns an empty list.
    """
    result = []
    for entry in profile_item.get("languages", []):
        lang = (entry.get("language") or "").strip()
        proficiency = (entry.get("proficiency") or "").lower()
        if not lang:
            continue
        if "native" in proficiency or "bilingual" in proficiency:
            continue
        result.append(lang)
    return result
