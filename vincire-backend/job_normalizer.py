"""
job_normalizer.py — Rule-based job title normalizer.

No AI used. Maps raw LinkedIn job titles to:
  - role_function : canonical function label (e.g. "SEO Manager")
  - seniority     : seniority tier (C-Level | Director | Manager | Senior | Mid | Junior | Founder | Advisor)

Strategy:
  1. Strip noise (emojis, extra symbols, parenthetical suffixes, conjunctions).
  2. Detect seniority from a priority-ordered keyword list.
  3. Match the cleaned title against role patterns (longest match wins).
  4. Falls back to a cleaned version of the original title if no pattern matches.
"""

import re
from typing import Optional

# ─── Seniority tiers (checked in order — first match wins) ───────────────────

_SENIORITY_PATTERNS: list[tuple[str, list[str]]] = [
    ("Founder / Co-founder", [
        "founder", "co-founder", "cofundador", "cofundadora",
        "fundador", "fundadora",
    ]),
    ("C-Level", [
        "ceo", "cto", "coo", "cmo", "cfo", "cpo", "cdo", "ciso", "chro",
        "chief executive", "chief technology", "chief operating",
        "chief marketing", "chief financial", "chief product",
        "chief data", "chief information security", "chief human",
        "director general", "presidente ejecutivo",
    ]),
    ("Director", [
        "director", "directora", "vp ", "vice president", "vicepresidente",
        "svp", "evp", "head of", "jefe de", "jefa de", "responsable de",
        "global head", "regional head", "country manager", "country head",
        "managing director", "general manager",
    ]),
    ("Manager", [
        "manager", "lead", "lider", "líder", "team lead",
        "area manager", "account manager", "project manager",
        "product manager", "brand manager", "campaign manager",
        "community manager", "content manager", "sales manager",
        "marketing manager", "operations manager", "hr manager",
        "encargado", "encargada", "coordinador", "coordinadora",
    ]),
    ("Senior", [
        "senior", "sr.", "sr ", "principal", "staff ",
        "experto", "experta", "especialista senior",
    ]),
    ("Junior", [
        "junior", "jr.", "jr ", "trainee", "intern", "becario", "becaria",
        "prácticas", "práctica", "aprendiz",
    ]),
    ("Advisor", [
        "advisor", "adviser", "asesor", "asesora", "consultant",
        "consultor", "consultora", "mentor", "mentora",
        "board member", "advisory board", "consejero", "consejera",
    ]),
    ("Mid", [
        "specialist", "especialista", "analyst", "analista",
        "executive", "ejecutivo", "ejecutiva", "associate",
    ]),
]

# ─── Role function patterns ───────────────────────────────────────────────────
# Format: (canonical_function, [title_fragments])
# Fragments are matched as substrings of the lowercased title.
# Longer/more-specific entries should appear first.

_ROLE_PATTERNS: list[tuple[str, list[str]]] = [

    # ── Marketing Digital ──
    ("SEO Manager",             ["seo manager", "seo lead", "head of seo", "director seo"]),
    ("SEO Specialist",          ["seo specialist", "seo specialist", "especialista seo", "seo analyst",
                                  "seo consultant", "seo strategist", "seo técnico", "seo & geo"]),
    ("SEM Specialist",          ["sem specialist", "sem manager", "paid search", "ppc specialist",
                                  "google ads specialist", "search engine marketing"]),
    ("Paid Social Specialist",  ["paid social", "facebook ads", "meta ads specialist",
                                  "social ads", "tiktok ads", "instagram ads"]),
    ("Performance Marketing",   ["performance marketing", "growth marketer", "growth hacker",
                                  "cro specialist", "acquisition specialist", "demand gen"]),
    ("Email Marketing Specialist", ["email marketing", "crm specialist", "marketing automation",
                                     "email campaign"]),
    ("Content Manager",         ["content manager", "content lead", "head of content",
                                  "content director", "editorial manager"]),
    ("Copywriter",              ["copywriter", "copy writer", "redactor", "redactora",
                                  "technical writer", "ux writer"]),
    ("Community Manager",       ["community manager", "social media manager", "social media specialist",
                                  "gestor de redes", "gestora de redes", "redes sociales"]),
    ("Influencer Marketing",    ["influencer marketing", "influencer manager", "creator marketing"]),
    ("Brand Manager",           ["brand manager", "brand director", "brand strategist",
                                  "brand identity", "branding manager"]),
    ("Marketing Director",      ["marketing director", "director of marketing", "director marketing",
                                  "directora de marketing", "chief marketing"]),
    ("Marketing Manager",       ["marketing manager", "marketing lead"]),

    # ── Comunicación y PR ──
    ("Communications Director", ["communications director", "director of communications",
                                   "director comunicación", "head of communications",
                                   "communication department", "head of communication"]),
    ("PR Manager",              ["pr manager", "public relations manager", "relaciones públicas",
                                  "gabinete de prensa"]),
    ("Communications Specialist", ["communications specialist", "corporate communications",
                                    "comunicación corporativa", "comunicación institucional"]),

    # ── Ventas ──
    ("Sales Director",          ["sales director", "director comercial", "directora comercial",
                                  "chief revenue", "vp sales", "vp of sales"]),
    ("Sales Manager",           ["sales manager", "manager comercial", "regional sales"]),
    ("Account Executive",       ["account executive", "ejecutivo de cuentas", "ejecutiva de cuentas"]),
    ("Account Manager",         ["account manager", "key account", "gestión de cuentas"]),
    ("Customer Success Manager",["customer success manager", "csm", "client success"]),
    ("Business Development",    ["business development", "biz dev", "desarrollo de negocio",
                                  "alianzas estratégicas", "partnerships manager"]),
    ("SDR / BDR",               ["sdr", "bdr", "sales development", "outbound sales"]),

    # ── Tecnología ──
    ("CTO",                     ["cto", "chief technology officer"]),
    ("Software Engineer",       ["software engineer", "software developer", "full stack developer",
                                  "fullstack developer", "backend developer", "frontend developer",
                                  "web developer", "mobile developer", "ios developer", "android developer"]),
    ("DevOps Engineer",         ["devops engineer", "platform engineer", "site reliability",
                                  "cloud engineer", "infrastructure engineer"]),
    ("Data Engineer",           ["data engineer", "analytics engineer", "etl developer",
                                  "data platform"]),
    ("Data Analyst",            ["data analyst", "business analyst", "bi analyst",
                                  "business intelligence", "analytics analyst"]),
    ("Data Scientist",          ["data scientist", "machine learning engineer", "ml engineer",
                                  "ai engineer", "nlp engineer"]),
    ("Product Manager",         ["product manager", "product owner", "head of product",
                                  "vp product", "gestión de producto"]),
    ("UX/UI Designer",          ["ux designer", "ui designer", "ux/ui", "product designer",
                                  "interaction designer", "ux researcher"]),
    ("Cybersecurity Specialist", ["cybersecurity", "ciberseguridad", "security engineer",
                                   "security analyst", "pentester", "infosec"]),

    # ── Diseño ──
    ("Graphic Designer",        ["graphic designer", "diseñador gráfico", "diseñadora gráfica",
                                  "motion designer", "visual designer"]),
    ("Web Designer",            ["web designer", "diseñador web", "diseñadora web", "webmaster"]),
    ("Art Director",            ["art director", "director de arte", "directora de arte",
                                  "creative director", "director creativo"]),

    # ── RRHH ──
    ("HR Director",             ["hr director", "director of hr", "director rrhh", "chro",
                                  "head of people", "people director"]),
    ("Talent Acquisition",      ["talent acquisition", "recruiter", "reclutador", "reclutadora",
                                  "headhunter", "technical recruiter", "sourcer"]),
    ("HR Manager",              ["hr manager", "hr business partner", "hrbp",
                                  "people operations", "people manager"]),

    # ── Finanzas ──
    ("CFO",                     ["cfo", "chief financial officer", "director financiero",
                                  "directora financiera"]),
    ("Finance Manager",         ["finance manager", "financial manager", "controller financiero",
                                  "financial controller"]),
    ("Financial Analyst",       ["financial analyst", "analista financiero", "analista financiera"]),

    # ── Consultoría ──
    ("Management Consultant",   ["management consultant", "strategy consultant",
                                  "consultor de estrategia", "consultora de estrategia"]),
    ("Digital Transformation",  ["transformación digital", "digital transformation",
                                  "innovación digital", "digital strategy"]),

    # ── Operaciones ──
    ("Operations Manager",      ["operations manager", "director de operaciones",
                                  "head of operations", "chief operating"]),
    ("Project Manager",         ["project manager", "program manager", "gestor de proyectos",
                                  "gestora de proyectos", "jefe de proyectos"]),

    # ── General executive ──
    ("CEO",                     ["ceo", "chief executive officer", "director general",
                                  "directora general", "presidente ejecutivo"]),
    ("COO",                     ["coo", "chief operating officer"]),
    ("General Manager",         ["general manager", "country manager", "regional manager"]),
]

# ─── Noise patterns to strip from titles ─────────────────────────────────────

_NOISE_RE = re.compile(
    r'[\U0001F300-\U0001FFFF'        # emoji
    r'\U00002700-\U000027BF'
    r'\U0001FA00-\U0001FA6F'
    r'\u2600-\u26FF]'
    r'|\s*[\|\/\\·•]\s*(?=[A-ZÁÉÍÓÚÑ])'  # separators before capitalised words
    r'|\s*[\(\[].{0,40}[\)\]]'            # parenthetical suffixes
    r'|\s+y\s+.*$'                        # " y ..." trailing conjunction (es)
    r'|\s+and\s+.*$'                      # " and ..." trailing conjunction (en)
    r'|\s+@\s+\w.*$',                     # " @ company" suffix
    re.IGNORECASE | re.UNICODE,
)

_MULTI_SPACE = re.compile(r'\s{2,}')


def _clean_title(title: str) -> str:
    t = _NOISE_RE.sub(' ', title)
    t = _MULTI_SPACE.sub(' ', t).strip()
    return t


def _detect_seniority(low: str) -> str:
    for tier, patterns in _SENIORITY_PATTERNS:
        for p in patterns:
            if p in low:
                return tier
    return "Mid"


def _detect_role_function(low: str) -> Optional[str]:
    best_label: Optional[str] = None
    best_len = 0
    for label, fragments in _ROLE_PATTERNS:
        for frag in fragments:
            if frag in low and len(frag) > best_len:
                best_len = len(frag)
                best_label = label
    return best_label


def normalize_job(title: str) -> dict:
    """
    Normalize a raw LinkedIn job title.

    Returns:
        {
            "role_function": str,   # canonical role (e.g. "SEO Specialist")
            "seniority":     str,   # tier (e.g. "Senior")
        }
    """
    if not title or not title.strip():
        return {"role_function": "Sin cargo", "seniority": "Mid"}

    cleaned = _clean_title(title)
    low = cleaned.lower()

    seniority = _detect_seniority(low)
    role_function = _detect_role_function(low)

    if not role_function:
        # Fallback: use cleaned title with title-case, truncated at 50 chars
        role_function = cleaned[:50].strip()

    return {
        "role_function": role_function,
        "seniority": seniority,
    }
