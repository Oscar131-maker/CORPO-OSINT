"""
degree_normalizer.py — Maps raw LinkedIn degree_name strings to canonical
academic fields / careers. No LLM used.

Strategy:
  1. Strip degree-level prefixes (Grado en, Bachelor of, Máster en, etc.)
  2. Score against a keyword map: field_name → [keywords]
  3. Return the field with the highest keyword match count.
  4. Falls back to a cleaned version of the original string if no match.

Returns both:
  - canonical_field  : e.g. "Marketing"
  - degree_level     : e.g. "Máster" | "Grado" | "Doctorado" | "Certificado" | "Otro"
"""

import re
from typing import Optional

# ─── Degree level detection ───────────────────────────────────────────────────
_LEVEL_PATTERNS: list[tuple[str, list[str]]] = [
    ("Doctorado", [
        "phd", "ph.d", "doctor", "doctorado", "doctorat", "doctorate",
        "dr.", "dphil",
    ]),
    ("Máster", [
        "máster", "master", "msc", "m.sc", "mba", "m.b.a", "meng", "m.eng",
        "magíster", "maestría", "maîtrise", "postgrad", "posgrado", "postgrado",
        "especialización", "especialidad", "diplôme",
    ]),
    ("Grado", [
        "grado", "licenciatura", "licenciado", "licenciada", "bachelor",
        "b.sc", "bsc", "b.a", "ba ", "b.eng", "beng", "ingeniería",
        "ingeniería", "architecture", "arquitectura",
    ]),
    ("Técnico", [
        "técnico", "técnica", "technician", "ciclo formativo", "fpgs",
        "formación profesional", "vocational",
    ]),
    ("Certificado", [
        "certificado", "certificación", "certificate", "certification",
        "diploma", "diplôme", "curso",
    ]),
]

# ─── Field keyword map ─────────────────────────────────────────────────────────
# canonical_field: [keywords that indicate this field]
_FIELD_MAP: list[tuple[str, list[str]]] = [

    # ── Business & Management ──
    ("Administración de Empresas",   ["business administration", "administración de empresas", "administración empresarial", "business management", "gestión empresarial", "dirección de empresas", "ade"]),
    ("MBA",                          ["mba", "master of business administration", "máster en administración"]),
    ("Economía",                     ["economía", "economics", "economic", "economiques"]),
    ("Finanzas",                     ["finanzas", "finance", "financial", "banca", "banking", "contabilidad y finanzas"]),
    ("Contabilidad",                 ["contabilidad", "accounting", "auditoría", "auditing"]),
    ("Comercio Internacional",       ["comercio internacional", "international business", "international trade", "negocios internacionales"]),
    ("Emprendimiento",               ["emprendimiento", "entrepreneurship", "startup"]),
    ("Gestión de Proyectos",         ["gestión de proyectos", "project management", "dirección de proyectos"]),
    ("Recursos Humanos",             ["recursos humanos", "human resources", "people management", "gestión del talento", "talent management"]),
    ("Operaciones",                  ["operaciones", "operations management", "supply chain", "logística", "logistics"]),

    # ── Marketing & Communications ──
    ("Marketing",                    ["marketing", "mercadeo", "mercadotecnia"]),
    ("Marketing Digital",            ["marketing digital", "digital marketing", "e-commerce marketing", "online marketing", "seo", "sem"]),
    ("Publicidad",                   ["publicidad", "advertising", "propaganda"]),
    ("Comunicación",                 ["comunicación", "communication", "comunicaciones"]),
    ("Relaciones Públicas",          ["relaciones públicas", "public relations", "pr "]),
    ("Periodismo",                   ["periodismo", "journalism", "journalist"]),
    ("Comunicación Audiovisual",     ["comunicación audiovisual", "audiovisual communication", "cine", "film", "cinematografía"]),
    ("Diseño Gráfico",               ["diseño gráfico", "graphic design", "diseño visual", "visual design"]),
    ("Diseño UX/UI",                 ["ux", "ui design", "user experience", "interaction design", "diseño de producto"]),
    ("Diseño Industrial",            ["diseño industrial", "industrial design", "product design"]),
    ("Bellas Artes",                 ["bellas artes", "fine arts", "arte"]),
    ("Moda",                         ["moda", "fashion", "diseño de moda"]),
    ("Fotografía",                   ["fotografía", "photography"]),

    # ── Technology & Engineering ──
    ("Informática / Ciencias de la Computación", ["informática", "computer science", "ciencias de la computación", "computación", "sistemas informaticos", "sistemas de información"]),
    ("Ingeniería de Software",       ["ingeniería de software", "software engineering", "software development", "desarrollo de software"]),
    ("Ingeniería Informática",       ["ingeniería informática", "computer engineering", "ingeniería en sistemas"]),
    ("Inteligencia Artificial",      ["inteligencia artificial", "artificial intelligence", "machine learning", "deep learning", "data science", "ciencia de datos"]),
    ("Ciberseguridad",               ["ciberseguridad", "cybersecurity", "seguridad informática", "information security"]),
    ("Redes y Telecomunicaciones",   ["redes", "telecomunicaciones", "telecommunications", "network", "networking"]),
    ("Ingeniería Eléctrica",         ["ingeniería eléctrica", "electrical engineering", "electrónica", "electronic engineering"]),
    ("Ingeniería Mecánica",          ["ingeniería mecánica", "mechanical engineering"]),
    ("Ingeniería Civil",             ["ingeniería civil", "civil engineering", "construcción"]),
    ("Ingeniería Industrial",        ["ingeniería industrial", "industrial engineering"]),
    ("Ingeniería Biomédica",         ["ingeniería biomédica", "biomedical engineering"]),
    ("Ingeniería Química",           ["ingeniería química", "chemical engineering"]),
    ("Arquitectura",                 ["arquitectura", "architecture"]),
    ("Urbanismo",                    ["urbanismo", "urban planning", "planeación urbana"]),
    ("Energías Renovables",          ["energías renovables", "renewable energy", "energía solar", "sostenibilidad energética"]),

    # ── Sciences ──
    ("Matemáticas",                  ["matemáticas", "mathematics", "math", "estadística", "statistics"]),
    ("Física",                       ["física", "physics"]),
    ("Química",                      ["química", "chemistry"]),
    ("Biología",                     ["biología", "biology", "biociencias"]),
    ("Biotecnología",                ["biotecnología", "biotechnology"]),
    ("Ciencias Ambientales",         ["medio ambiente", "environmental", "ciencias ambientales", "ecología"]),
    ("Geología",                     ["geología", "geology", "geociencias"]),
    ("Astronomía",                   ["astronomía", "astronomy", "astrofísica"]),

    # ── Health & Medicine ──
    ("Medicina",                     ["medicina", "medicine", "médico", "doctor en medicina"]),
    ("Enfermería",                   ["enfermería", "nursing"]),
    ("Farmacia",                     ["farmacia", "pharmacy", "pharmaceutical"]),
    ("Odontología",                  ["odontología", "dentistry", "dental"]),
    ("Veterinaria",                  ["veterinaria", "veterinary"]),
    ("Fisioterapia",                 ["fisioterapia", "physical therapy", "physiotherapy"]),
    ("Psicología",                   ["psicología", "psychology", "psychological"]),
    ("Nutrición",                    ["nutrición", "nutrition", "dietética"]),
    ("Salud Pública",                ["salud pública", "public health", "epidemiología"]),

    # ── Social Sciences & Humanities ──
    ("Derecho",                      ["derecho", "law", "jurídico", "ciencias jurídicas", "legal"]),
    ("Ciencias Políticas",           ["ciencias políticas", "political science", "política"]),
    ("Sociología",                   ["sociología", "sociology"]),
    ("Antropología",                 ["antropología", "anthropology"]),
    ("Historia",                     ["historia", "history"]),
    ("Filosofía",                    ["filosofía", "philosophy"]),
    ("Geografía",                    ["geografía", "geography"]),
    ("Trabajo Social",               ["trabajo social", "social work"]),
    ("Educación",                    ["educación", "education", "pedagogía", "pedagogy", "docencia", "teaching"]),
    ("Idiomas / Lingüística",        ["lingüística", "linguistics", "idiomas", "languages", "traducción", "translation", "interpretación", "filología"]),

    # ── Arts & Humanities ──
    ("Música",                       ["música", "music", "conservatorio"]),
    ("Teatro",                       ["teatro", "dramatic arts", "actuación", "acting"]),
    ("Literatura",                   ["literatura", "literature", "letras"]),

    # ── Finance & Legal ──
    ("Relaciones Internacionales",   ["relaciones internacionales", "international relations"]),
    ("Turismo y Hostelería",         ["turismo", "tourism", "hostelería", "hospitality", "hotelería"]),
    ("Gastronomía",                  ["gastronomía", "gastronomy", "culinary", "cocina"]),
    ("Deporte",                      ["ciencias del deporte", "sports science", "actividad física", "educación física"]),
    ("Seguridad y Defensa",          ["seguridad", "defensa", "military", "criminología", "criminalogy"]),
]

# Strip degree-level prefixes
_LEVEL_STRIP_RE = re.compile(
    r'^(grado\s+en|bachelor\s+(?:of|in|en)|licenciatura\s+en|licenciado\s+en|'
    r'licenciada\s+en|m[aá]ster\s+en|master\s+(?:of|in|en)|maestr[ií]a\s+en|'
    r'magíster\s+en|mba\s+en|doctorado\s+en|doctor\s+(?:of|in|en)|'
    r'especialización\s+en|postg?rado\s+en|técnico\s+en|técnica\s+en|'
    r'ingenier[ií]a\s+en|diploma\s+(?:of|in|en)|certificado\s+en|'
    r'curso\s+de|ciclo\s+formativo\s+de)\s+',
    re.IGNORECASE,
)


def _detect_level(raw: str) -> str:
    low = raw.lower()
    for level, patterns in _LEVEL_PATTERNS:
        for p in patterns:
            if p in low:
                return level
    return "Otro"


def _strip_level(raw: str) -> str:
    return _LEVEL_STRIP_RE.sub('', raw).strip()


def normalize_degree(raw_degree: str) -> dict:
    """
    Normalize a raw LinkedIn degree_name.

    Returns:
        {
            "canonical_field": str,   # e.g. "Marketing Digital"
            "degree_level":    str,   # e.g. "Máster"
        }
    """
    if not raw_degree or not raw_degree.strip():
        return {"canonical_field": "", "degree_level": "Otro"}

    level = _detect_level(raw_degree)
    stripped = _strip_level(raw_degree).lower()

    best_field: Optional[str] = None
    best_score = 0

    for field, keywords in _FIELD_MAP:
        score = 0
        for kw in keywords:
            if kw in stripped:
                score += len(kw)   # longer match = more specific
        if score > best_score:
            best_score = score
            best_field = field

    if not best_field:
        # fallback: title-case the stripped original, truncated
        best_field = stripped[:60].strip().title()

    return {
        "canonical_field": best_field,
        "degree_level": level,
    }


def extract_education_data(profile_item: dict) -> list[dict]:
    """
    Extract all education entries from a profile_item and normalize each one.

    Returns list of:
        {
            "school": str,
            "degree_name": str,
            "canonical_field": str,
            "degree_level": str,
        }
    """
    result = []
    for edu in profile_item.get("education", []):
        raw_degree = edu.get("degree_name") or edu.get("degree") or ""
        norm = normalize_degree(raw_degree)
        result.append({
            "school": edu.get("school", ""),
            "degree_name": raw_degree,
            "canonical_field": norm["canonical_field"],
            "degree_level": norm["degree_level"],
        })
    return result
