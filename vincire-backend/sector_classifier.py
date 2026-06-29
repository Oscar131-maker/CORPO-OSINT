"""
sector_classifier.py — Rule-based hierarchical sector/subsector classifier.

No AI used. Uses a two-level taxonomy:
  - Level 1 (SUBSECTORS): specific disciplines — win over generic when scored higher.
  - Level 2 (SECTORS): broad industries — fallback when no subsector matches well.

Subsectors always override their parent sector if they score above the minimum.
This avoids "Marketing Digital" when the person is clearly an "SEO Specialist".

Scoring weights per field:
  title/headline  : 5  (direct role signal — highest priority)
  about           : 3  (self-description)
  company         : 2  (company name context)
  company_profile : 1  (weak contextual signal)

Minimum score to assign: 4 (requires at least title OR 2 about keywords).
"""

import re
from typing import Optional

# ─── Level 1: Subsectors (specific) ──────────────────────────────────────────
# These are checked first and take priority over parent sectors when score ≥ threshold.
# Format: (canonical_label, parent_sector, [keywords])

SUBSECTORS: list[tuple[str, str, list[str]]] = [

    # ── Marketing Digital subsectors ──
    ("SEO / Posicionamiento Web", "Marketing Digital", [
        "seo", "search engine optimization", "posicionamiento web", "posicionamiento orgánico",
        "on-page seo", "off-page seo", "technical seo", "seo técnico", "link building",
        "keyword research", "google search console", "google analytics", "seo manager",
        "seo specialist", "seo strategist", "seo consultant", "especialista seo",
        "orgánico", "organic search", "core web vitals", "page speed", "ahrefs", "semrush",
        "screaming frog", "serp", "geo", "generative engine optimization",
    ]),
    ("SEM / Paid Search", "Marketing Digital", [
        "sem", "paid search", "google ads", "search ads", "ppc", "pay per click",
        "adwords", "google adwords", "campaña de búsqueda", "search campaign",
        "quality score", "ad auction", "bidding strategy", "sem specialist",
        "paid search manager", "google shopping",
    ]),
    ("Paid Social / Social Ads", "Marketing Digital", [
        "paid social", "facebook ads", "meta ads", "instagram ads", "linkedin ads",
        "tiktok ads", "twitter ads", "social advertising", "social paid",
        "gestión de anuncios", "ads manager", "campaign manager social",
        "performance social", "social media ads",
    ]),
    ("Performance Marketing", "Marketing Digital", [
        "performance marketing", "growth hacking", "growth marketing",
        "cpa", "cpc", "roas", "roi marketing", "conversion rate optimization",
        "cro", "landing page optimization", "a/b testing", "funnel optimization",
        "acquisition marketing", "demand generation", "demand gen",
        "marketing performance", "attribution",
    ]),
    ("Email Marketing & CRM", "Marketing Digital", [
        "email marketing", "email automation", "crm marketing", "hubspot",
        "marketo", "klaviyo", "mailchimp", "salesforce marketing cloud",
        "customer lifecycle", "drip campaign", "newsletter", "automation flows",
        "lead nurturing", "marketing automation", "retention marketing",
    ]),
    ("Content Marketing & SEO Content", "Marketing Digital", [
        "content marketing", "marketing de contenidos", "content strategy",
        "estrategia de contenidos", "content creation", "creación de contenidos",
        "blogging", "copywriting", "redacción web", "ux writing",
        "content writer", "technical writer", "content manager", "editorial",
        "storytelling", "branded content",
    ]),
    ("Social Media & Community Management", "Marketing Digital", [
        "social media", "community manager", "community management",
        "redes sociales", "instagram", "tiktok", "twitter", "linkedin management",
        "social media strategy", "social media manager", "gestión de redes",
        "social media specialist", "contenido para redes",
    ]),
    ("Influencer Marketing", "Marketing Digital", [
        "influencer marketing", "influencer", "creator economy", "ugc",
        "branded partnership", "influencer relations", "talent management",
        "creator marketing", "nano influencer", "micro influencer",
    ]),
    ("Branding & Identidad de Marca", "Marketing Digital", [
        "branding", "brand strategy", "brand identity", "identidad de marca",
        "brand management", "brand manager", "brand director", "brand positioning",
        "rebranding", "brand experience", "brand equity",
    ]),

    # ── Tecnología subsectors ──
    ("Desarrollo de Software", "Tecnología & Software", [
        "software developer", "software engineer", "full stack", "fullstack",
        "backend developer", "frontend developer", "web developer",
        "mobile developer", "ios developer", "android developer",
        "react", "vue", "angular", "node.js", "python developer", "java developer",
        "developer", "desarrollador", "programador", "software development",
        "desarrollo de software",
    ]),
    ("DevOps & Cloud", "Tecnología & Software", [
        "devops", "cloud", "aws", "azure", "gcp", "google cloud", "kubernetes",
        "docker", "terraform", "infrastructure as code", "ci/cd", "sre",
        "site reliability", "platform engineer", "cloud architect",
        "cloud engineer", "mlops",
    ]),
    ("Ciberseguridad", "Tecnología & Software", [
        "ciberseguridad", "cybersecurity", "seguridad informática",
        "ethical hacking", "pentesting", "penetration testing", "soc",
        "security operations", "infosec", "information security",
        "zero trust", "vulnerability", "siem", "threat intelligence",
        "security engineer", "security analyst",
    ]),
    ("Data & Analytics", "Tecnología & Software", [
        "data analyst", "data analysis", "business intelligence", "bi",
        "tableau", "power bi", "looker", "data studio", "sql", "data engineer",
        "data warehouse", "etl", "dbt", "analytics engineer", "data ops",
        "reporting", "kpi dashboard", "metrics", "análisis de datos",
    ]),
    ("Inteligencia Artificial & ML", "Tecnología & Software", [
        "inteligencia artificial", "artificial intelligence", "machine learning",
        "deep learning", "nlp", "natural language processing", "computer vision",
        "generative ai", "llm", "large language model", "transformers",
        "neural network", "ai engineer", "ml engineer", "data scientist",
        "mlops", "ai researcher", "prompt engineer", "ai product",
        "feature engineering", "model training",
    ]),
    ("Product Management", "Tecnología & Software", [
        "product manager", "product owner", "product lead", "head of product",
        "vp product", "cpo", "product strategy", "roadmap", "user stories",
        "product discovery", "product development", "agile product",
        "gestión de producto", "product designer",
    ]),

    # ── Ventas subsectors ──
    ("Business Development", "Ventas & Comercial", [
        "business development", "biz dev", "bd manager", "partnerships",
        "alianzas estratégicas", "strategic alliances", "channel development",
        "new business", "market expansion", "go to market", "gtm",
    ]),
    ("Sales Development / SDR", "Ventas & Comercial", [
        "sdr", "bdr", "sales development representative", "business development representative",
        "outbound sales", "cold calling", "cold email", "prospección",
        "lead generation sales", "sales prospecting", "appointment setting",
    ]),
    ("Account Management / Customer Success", "Ventas & Comercial", [
        "account manager", "account executive", "customer success", "csm",
        "customer success manager", "client success", "gestión de cuentas",
        "retención de clientes", "upsell", "cross-sell", "churn reduction",
        "client management", "key account",
    ]),

    # ── Diseño subsectors ──
    ("Diseño Gráfico & Visual", "Medios, Contenido & Entretenimiento", [
        "diseño gráfico", "graphic design", "diseñador gráfico", "graphic designer",
        "illustrator", "ilustración", "motion graphics", "after effects",
        "adobe suite", "photoshop", "indesign", "brand design", "visual identity",
        "design studio", "diseño visual",
    ]),
    ("UX/UI Design", "Tecnología & Software", [
        "ux design", "ui design", "ux/ui", "user experience", "user interface",
        "interaction design", "wireframing", "prototyping", "figma", "sketch",
        "usability", "design thinking", "ux researcher", "product design",
        "service design",
    ]),
    ("Diseño Web", "Tecnología & Software", [
        "web design", "diseño web", "webmaster", "diseñador web",
        "wordpress developer", "wordpress", "elementor", "webflow",
        "landing page design", "diseño de sitios web",
    ]),

    # ── Comunicación subsectors ──
    ("Comunicación Corporativa & PR", "Medios, Contenido & Entretenimiento", [
        "comunicación corporativa", "corporate communications", "relaciones públicas",
        "public relations", "pr manager", "pr specialist", "gabinete de prensa",
        "press office", "media relations", "spokesperson", "portavoz",
        "comunicación institucional", "imagen corporativa",
    ]),
    ("Periodismo & Medios", "Medios, Contenido & Entretenimiento", [
        "periodismo", "journalism", "periodista", "journalist", "redactor",
        "reportero", "reporter", "editor", "chief editor", "editorial director",
        "news", "noticias", "medio de comunicación", "newsroom",
        "digital journalism", "periodismo digital",
    ]),
    ("Producción Audiovisual & Vídeo", "Medios, Contenido & Entretenimiento", [
        "producción audiovisual", "video production", "productor audiovisual",
        "realizador", "director de cine", "cinematografía", "videographer",
        "youtube", "video editor", "montaje", "post producción",
        "streaming production", "live streaming",
    ]),

    # ── RRHH subsectors ──
    ("Talent Acquisition & Recruitment", "Recursos Humanos & Talento", [
        "talent acquisition", "reclutamiento", "recruitment", "recruiter",
        "headhunter", "headhunting", "talent sourcing", "sourcer",
        "executive search", "selección de personal", "hiring manager",
        "staffing", "technical recruiter",
    ]),
    ("People Operations & HR Business", "Recursos Humanos & Talento", [
        "people ops", "people operations", "hr business partner", "hrbp",
        "hr generalist", "hr manager", "gestión de personas",
        "employee experience", "onboarding", "cultura organizacional",
        "organizational culture", "engagement", "people analytics",
    ]),

    # ── Finanzas subsectors ──
    ("Fintech & Pagos Digitales", "Finanzas & Banca", [
        "fintech", "pagos digitales", "digital payments", "payment gateway",
        "pasarela de pago", "neobank", "challenger bank", "open banking",
        "api banking", "insurtech", "wealthtech", "regtech",
        "criptomonedas", "crypto", "blockchain finance", "defi",
    ]),
    ("Investment & Private Equity", "Finanzas & Banca", [
        "private equity", "venture capital", "vc", "investment banking",
        "m&a", "mergers and acquisitions", "fusiones y adquisiciones",
        "due diligence", "portfolio management", "fund manager",
        "capital riesgo", "angel investor", "startup investment",
    ]),

    # ── E-commerce subsectors ──
    ("E-commerce & Marketplaces", "E-commerce & Retail", [
        "ecommerce", "e-commerce", "comercio electrónico", "shopify",
        "woocommerce", "magento", "prestashop", "amazon seller",
        "marketplace", "tienda online", "dropshipping", "fulfillment",
        "amazon", "ebay", "etsy", "mercadolibre",
    ]),

    # ── Energía subsectors ──
    ("Energías Renovables", "Energía & Sostenibilidad", [
        "energía solar", "solar energy", "energía eólica", "wind energy",
        "fotovoltaico", "photovoltaic", "instalador solar", "parque solar",
        "energía renovable", "renewable energy", "hidrógeno verde",
        "green hydrogen", "biomasa", "biomass",
    ]),
    ("Sostenibilidad & ESG", "Energía & Sostenibilidad", [
        "sostenibilidad", "sustainability", "esg", "environmental social governance",
        "responsabilidad social corporativa", "csr", "huella de carbono",
        "carbon footprint", "economía circular", "circular economy",
        "net zero", "descarbonización", "decarbonization", "medio ambiente",
    ]),

    # ── Salud subsectors ──
    ("Salud Digital & HealthTech", "Salud & Ciencias de la Vida", [
        "healthtech", "medtech", "digital health", "salud digital",
        "telemedicina", "telehealth", "wearables salud", "health app",
        "historia clínica digital", "electronic health record", "ehr",
        "hospital software", "healthcare technology",
    ]),
    ("Farmacéutica & Biotech", "Salud & Ciencias de la Vida", [
        "farmacéutica", "pharmaceutical", "biotech", "biotecnología",
        "life sciences", "ciencias de la vida", "clinical trials",
        "ensayos clínicos", "regulatory affairs", "drug development",
        "medical affairs", "farma",
    ]),

    # ── Educación subsectors ──
    ("EdTech & Formación Online", "Educación & e-Learning", [
        "edtech", "e-learning", "lms", "learning management system",
        "plataforma educativa", "mooc", "cursos online", "online courses",
        "formación online", "digital learning", "microlearning",
        "instructional design", "diseño instruccional",
    ]),

    # ── Legal subsectors ──
    ("LegalTech", "Legal & Jurídico", [
        "legaltech", "legal technology", "legal tech", "software jurídico",
        "contratos inteligentes", "smart contracts", "automatización legal",
        "legal automation", "e-discovery", "legal ops",
    ]),
]

# ─── Level 2: Broad sectors (fallback) ───────────────────────────────────────
# Format: (canonical_label, [keywords])

SECTORS: list[tuple[str, list[str]]] = [
    ("Tecnología & Software", [
        "software", "saas", "tech", "tecnología", "technology", "developer",
        "desarrollo", "programación", "programming", "cto", "engineering",
        "ingeniería de software", "fullstack", "backend", "frontend", "devops",
        "cloud", "aws", "azure", "gcp", "kubernetes", "api", "plataforma digital",
        "startup tecnológica", "erp",
    ]),
    ("Marketing Digital", [
        "marketing digital", "digital marketing", "marketing online",
        "estrategia digital", "publicidad digital", "agencia de marketing",
        "growth", "inbound marketing", "outbound marketing",
    ]),
    ("Ventas & Comercial", [
        "ventas", "sales", "comercial", "account executive", "account manager",
        "sales manager", "director comercial", "revenue", "salesforce",
        "pipeline", "b2b sales",
    ]),
    ("Finanzas & Banca", [
        "finanzas", "finance", "banca", "banking", "banco", "bank",
        "inversión", "investment", "contabilidad", "accounting",
        "auditoría", "cfo", "tesorería", "seguros", "insurance",
    ]),
    ("Salud & Ciencias de la Vida", [
        "salud", "health", "medicina", "medical", "médico", "doctor",
        "clínica", "clinic", "hospital", "farmacéutica", "pharmaceutical",
        "enfermería", "odontología", "psicología", "nutrición",
    ]),
    ("Educación & e-Learning", [
        "educación", "education", "e-learning", "edtech", "docente",
        "profesor", "teacher", "trainer", "formación", "training",
        "universidad", "university", "colegio", "school", "academia",
    ]),
    ("Consultoría & Estrategia", [
        "consultoría", "consulting", "consultant", "strategy", "estrategia",
        "advisory", "asesoría", "asesor", "advisor", "management consulting",
        "transformación digital", "bpo", "outsourcing",
    ]),
    ("Recursos Humanos & Talento", [
        "recursos humanos", "human resources", "hr", "talent", "talento",
        "reclutamiento", "recruitment", "staffing", "employer branding",
        "people management", "chro", "hr director",
    ]),
    ("Inmobiliario & Construcción", [
        "inmobiliario", "real estate", "bienes raíces", "construcción",
        "construction", "arquitectura", "proptech", "urbanismo",
        "infraestructura", "ingeniería civil", "obras",
    ]),
    ("Legal & Jurídico", [
        "abogado", "lawyer", "attorney", "legal", "jurídico", "derecho",
        "law", "bufete", "litigación", "compliance", "regulatorio",
        "propiedad intelectual",
    ]),
    ("Logística & Supply Chain", [
        "logística", "logistics", "supply chain", "cadena de suministro",
        "transporte", "distribución", "almacenamiento", "warehouse",
        "fulfillment", "aduanas", "3pl",
    ]),
    ("Manufactura & Industria", [
        "manufactura", "manufacturing", "industrial", "producción",
        "planta", "factory", "lean", "six sigma", "calidad",
        "ingeniería industrial", "minería", "petróleo", "gas",
        "química", "metalúrgica",
    ]),
    ("E-commerce & Retail", [
        "ecommerce", "e-commerce", "retail", "comercio electrónico",
        "marketplace", "tienda online", "omnichannel", "merchandising",
        "category management", "punto de venta",
    ]),
    ("Medios, Contenido & Entretenimiento", [
        "medios", "media", "periodismo", "journalism", "comunicación",
        "entretenimiento", "entertainment", "producción audiovisual",
        "podcast", "streaming", "gaming", "música", "editorial",
        "fotografía", "diseño gráfico", "publicidad", "agencia creativa",
    ]),
    ("Gobierno & Sector Público", [
        "gobierno", "government", "sector público", "ministerio",
        "municipio", "alcaldía", "legislativo", "política pública",
        "regulación", "entidad pública",
    ]),
    ("ONG & Sector Social", [
        "ong", "ngo", "nonprofit", "fundación", "foundation",
        "asociación", "impacto social", "responsabilidad social",
        "voluntariado", "desarrollo social", "humanitario",
    ]),
    ("Turismo & Hospitalidad", [
        "turismo", "tourism", "hospitalidad", "hospitality", "hotel",
        "restaurante", "gastronomía", "viajes", "travel", "aerolínea",
    ]),
    ("Agro & Alimentación", [
        "agricultura", "agriculture", "agro", "agtech", "alimentos",
        "food", "alimentación", "ganadería", "pesca", "agroindustria",
    ]),
    ("Energía & Sostenibilidad", [
        "energía renovable", "renewable energy", "solar", "eólica",
        "sostenibilidad", "sustainability", "cleantech", "green tech",
        "carbono", "economía circular",
    ]),
]

# ─── Scoring config ───────────────────────────────────────────────────────────
_MIN_SCORE = 4          # minimum to assign any label
_SUBSECTOR_BONUS = 2    # extra bonus added to subsector scores to prefer specificity


def _normalize(text: str) -> str:
    return text.lower()


def _score_text(text: str, keywords: list[str]) -> int:
    """Count how many keywords appear in text (substring match, case-insensitive)."""
    if not text:
        return 0
    norm = _normalize(text)
    return sum(1 for kw in keywords if kw in norm)


def _weighted_score(
    title: str,
    headline: str,
    about: str,
    company: str,
    company_profile: str,
    keywords: list[str],
) -> int:
    score = 0
    score += _score_text(title, keywords) * 5
    score += _score_text(headline, keywords) * 5
    score += _score_text(about, keywords) * 3
    score += _score_text(company, keywords) * 2
    score += _score_text(company_profile, keywords) * 1
    return score


def classify_sector(
    title: str = "",
    headline: str = "",
    company: str = "",
    about: str = "",
    company_profile: str = "",
) -> str:
    """
    Classify using two-level hierarchy: subsectors first, then broad sectors.

    A subsector always wins over its parent sector when both score above minimum,
    ensuring e.g. "SEO / Posicionamiento Web" beats "Marketing Digital".

    Returns the canonical label string or "Sin clasificar".
    """
    fields = dict(
        title=title, headline=headline, about=about,
        company=company, company_profile=company_profile
    )

    best_subsector_label: Optional[str] = None
    best_subsector_score = 0

    for label, _parent, keywords in SUBSECTORS:
        score = _weighted_score(keywords=keywords, **fields)
        if score > best_subsector_score:
            best_subsector_score = score
            best_subsector_label = label

    best_sector_label: Optional[str] = None
    best_sector_score = 0

    for label, keywords in SECTORS:
        score = _weighted_score(keywords=keywords, **fields)
        if score > best_sector_score:
            best_sector_score = score
            best_sector_label = label

    # Subsector wins if it has a meaningful score
    effective_subsector_score = best_subsector_score + _SUBSECTOR_BONUS
    if best_subsector_label and effective_subsector_score >= _MIN_SCORE:
        if effective_subsector_score >= best_sector_score or best_sector_score < _MIN_SCORE:
            return best_subsector_label

    if best_sector_label and best_sector_score >= _MIN_SCORE:
        return best_sector_label

    return "Sin clasificar"


def classify_from_profile_data(
    profile_data: dict,
    company_profile_text: str = "",
) -> str:
    """
    Convenience wrapper that accepts the structured profile_data dict
    produced by phase2_mapping.
    """
    return classify_sector(
        title=profile_data.get("title", ""),
        headline=profile_data.get("headline", ""),
        company=profile_data.get("company", ""),
        about=profile_data.get("about", ""),
        company_profile=company_profile_text,
    )
