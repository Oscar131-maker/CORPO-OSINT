import { useMemo, useState } from 'react'
import { SearchIcon, TagIcon, MapPinIcon, GraduationCapIcon, BuildingIcon, UserIcon, XCircleIcon } from '../Icons'
import { SearchableSelect } from './SearchableSelect'

// ─── Semantic keyword scorer ──────────────────────────────────────────────────
function tokenize(text) {
  return (text || '').toLowerCase().replace(/[^\wáéíóúüñ\s]/g, ' ').split(/\s+/).filter(Boolean)
}
function semanticMatch(query, a) {
  if (!query.trim()) return true
  const p = a.person || {}
  const terms = tokenize(query)
  const blob = [
    p.fullname, p.title, p.headline, p.company, p.city, p.country,
    p.university, p.native_language, a.sector, a.role_function, a.seniority,
    ...(p.schools || []), ...(p.canonical_fields || []),
    ...(p.secondary_languages || []),
    ...(a.metadata?.tech_stack || []), ...(p.technologies || []),
    a.domain, ...Object.values(a.sections || {}),
  ].join(' ')
  const tokens = tokenize(blob)
  return terms.every(term => tokens.some(t => t.includes(term) || term.includes(t)))
}

// ─── Facet extraction ─────────────────────────────────────────────────────────
const SENIORITY_ORDER = ['C-Level', 'Founder / Co-founder', 'Director', 'Manager', 'Senior', 'Advisor', 'Mid', 'Junior']

function extractFacets(analyses) {
  const sectors = new Set(), seniorities = new Set(), countries = new Set()
  const cities = new Set(), techs = new Set(), companies = new Set()
  const schools = new Set(), fields = new Set(), nativeLangs = new Set()
  const secLangs = new Set(), titles = new Set()

  for (const a of analyses) {
    const p = a.person || {}
    if (a.sector && a.sector !== 'Sin clasificar') sectors.add(a.sector)
    if (a.seniority) seniorities.add(a.seniority)
    if (p.country) countries.add(p.country)
    if (p.city) cities.add(p.city)
    if (p.company) companies.add(p.company)
    if (p.native_language) nativeLangs.add(p.native_language)
    ;(p.secondary_languages || []).forEach(l => secLangs.add(l))
    ;(p.schools || []).forEach(s => schools.add(s))
    ;(p.canonical_fields || []).forEach(f => fields.add(f))
    ;(a.metadata?.tech_stack || p.technologies || []).forEach(t => techs.add(t))
    if (a.role_function) titles.add(a.role_function)
  }

  return {
    sectors: [...sectors].sort(),
    seniorities: SENIORITY_ORDER.filter(s => seniorities.has(s)),
    countries: [...countries].sort(),
    cities: [...cities].sort(),
    companies: [...companies].sort(),
    techs: [...techs].sort(),
    schools: [...schools].sort(),
    fields: [...fields].sort(),
    nativeLangs: [...nativeLangs].sort(),
    secLangs: [...secLangs].sort(),
    titles: [...titles].sort(),
  }
}

// ─── Filter logic ─────────────────────────────────────────────────────────────
const EMPTY_FILTERS = {
  keyword: '', sector: '', seniority: '', country: '', city: '',
  tech: '', company: '', title: '', school: '', field: '',
  nativeLang: '', secLang: '',
}

function applyFilters(analyses, f) {
  return analyses.filter(a => {
    const p = a.person || {}
    if (f.keyword && !semanticMatch(f.keyword, a)) return false
    if (f.sector && a.sector !== f.sector) return false
    if (f.seniority && a.seniority !== f.seniority) return false
    if (f.country && p.country !== f.country) return false
    if (f.city) { const q = f.city.toLowerCase(); if (!(p.city||'').toLowerCase().includes(q)) return false }
    if (f.tech && !((a.metadata?.tech_stack||[]).includes(f.tech)||(p.technologies||[]).includes(f.tech))) return false
    if (f.company) { const q = f.company.toLowerCase(); if (!(p.company||'').toLowerCase().includes(q) && !(a.domain||'').toLowerCase().includes(q)) return false }
    if (f.title) { const q = f.title.toLowerCase(); if (!(p.title||'').toLowerCase().includes(q) && !(a.role_function||'').toLowerCase().includes(q)) return false }
    if (f.school && !(p.schools || []).includes(f.school)) return false
    if (f.field && !(p.canonical_fields || []).includes(f.field)) return false
    if (f.nativeLang && p.native_language !== f.nativeLang) return false
    if (f.secLang && !(p.secondary_languages || []).includes(f.secLang)) return false
    return true
  })
}

// ─── Person result card ───────────────────────────────────────────────────────
function PersonCard({ analysis, onSelect }) {
  const p = analysis.person || {}
  const tech = analysis.metadata?.tech_stack || p.technologies || []
  const location = [p.city, p.country].filter(Boolean).join(', ')
  const proxyUrl = p.picture_url
    ? `http://localhost:8000/api/proxy/avatar?url=${encodeURIComponent(p.picture_url)}`
    : ''

  return (
    <div className="search-card" onClick={() => onSelect(analysis.id)}>
      <div className="search-card-avatar">
        {proxyUrl
          ? <img src={proxyUrl} alt={p.fullname} onError={e => { e.currentTarget.style.display = 'none' }} />
          : <UserIcon />}
      </div>
      <div className="search-card-body">
        <div className="search-card-name">{p.fullname || '—'}</div>
        <div className="search-card-sub">{p.title || p.headline || ''}{p.company ? ` · ${p.company}` : ''}</div>
        <div className="search-card-chips">
          {analysis.sector && analysis.sector !== 'Sin clasificar' && <span className="search-chip search-chip-sector">{analysis.sector}</span>}
          {analysis.seniority && <span className="search-chip search-chip-seniority">{analysis.seniority}</span>}
          {location && <span className="search-chip search-chip-location"><MapPinIcon /> {location}</span>}
          {p.native_language && <span className="search-chip search-chip-lang">🗣 {p.native_language}</span>}
          {tech.slice(0, 2).map(t => <span key={t} className="search-chip search-chip-tech">{t}</span>)}
          {tech.length > 2 && <span className="search-chip search-chip-more">+{tech.length - 2}</span>}
        </div>
        {(p.schools || []).length > 0 && (
          <div className="search-card-uni"><GraduationCapIcon /> {(p.schools || []).slice(0, 2).join(' · ')}</div>
        )}
      </div>
      {analysis.domain && (
        <a
          className="search-card-domain"
          href={p.company_website || `https://${analysis.domain}`}
          target="_blank"
          rel="noopener noreferrer"
          onClick={e => e.stopPropagation()}
        >
          {analysis.domain}
        </a>
      )}
    </div>
  )
}

// ─── Filter row ───────────────────────────────────────────────────────────────
function FilterRow({ label, icon, children }) {
  return (
    <div className="filter-row">
      <div className="filter-row-label">{icon && <span className="filter-row-icon">{icon}</span>}{label}</div>
      <div className="filter-row-control">{children}</div>
    </div>
  )
}

// ─── Main component ───────────────────────────────────────────────────────────
export function SearchView({ analyses, onSelect }) {
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [filtersOpen, setFiltersOpen] = useState(true)

  const set = (key, val) => setFilters(f => ({ ...f, [key]: val }))
  const clearAll = () => setFilters(EMPTY_FILTERS)

  const facets = useMemo(() => extractFacets(analyses), [analyses])
  const results = useMemo(() => applyFilters(analyses, filters), [analyses, filters])
  const activeCount = Object.values(filters).filter(Boolean).length

  return (
    <div className="search-view">
      {/* ── Left filter sidebar + Right results ── */}
      <aside className="search-sidebar">
        {/* Header inside sidebar */}
        <div className="search-sidebar-header">
          <span className="search-title">Filtros</span>
          {activeCount > 0 && (
            <button className="clear-filters-btn" onClick={clearAll}>
              <XCircleIcon /> Limpiar ({activeCount})
            </button>
          )}
        </div>

        {/* Keyword */}
        <div className="search-keyword-bar">
          <div className="search-keyword-wrapper">
            <SearchIcon />
            <input
              className="search-keyword-input"
              placeholder="Palabra clave…"
              value={filters.keyword}
              onChange={e => set('keyword', e.target.value)}
            />
            {filters.keyword && <button className="search-keyword-clear" onClick={() => set('keyword', '')}>✕</button>}
          </div>
        </div>

        {/* Filter groups */}
        <div className="search-sidebar-filters">
          <div className="filter-section-title">Clasificación</div>
          <FilterRow label="Sector">
            <SearchableSelect options={facets.sectors} value={filters.sector} onChange={v => set('sector', v)} emptyLabel="Todos los sectores" placeholder="Buscar sector…" />
          </FilterRow>
          <FilterRow label="Seniority">
            <SearchableSelect options={facets.seniorities} value={filters.seniority} onChange={v => set('seniority', v)} emptyLabel="Cualquier nivel" placeholder="Buscar nivel…" />
          </FilterRow>
          <FilterRow label="Cargo">
            <SearchableSelect options={facets.titles} value={filters.title} onChange={v => set('title', v)} emptyLabel="Cualquier cargo" placeholder="Buscar cargo…" />
          </FilterRow>
          <FilterRow label="Empresa">
            <SearchableSelect options={facets.companies} value={filters.company} onChange={v => set('company', v)} emptyLabel="Todas las empresas" placeholder="Buscar empresa…" />
          </FilterRow>

          <div className="filter-section-title">Ubicación</div>
          <FilterRow label="País">
            <SearchableSelect options={facets.countries} value={filters.country} onChange={v => set('country', v)} emptyLabel="Todos los países" placeholder="Buscar país…" />
          </FilterRow>
          <FilterRow label="Ciudad">
            <SearchableSelect options={facets.cities} value={filters.city} onChange={v => set('city', v)} emptyLabel="Todas las ciudades" placeholder="Buscar ciudad…" />
          </FilterRow>

          <div className="filter-section-title">Educación</div>
          <FilterRow label="Universidad / Escuela">
            <SearchableSelect options={facets.schools} value={filters.school} onChange={v => set('school', v)} emptyLabel="Todas las instituciones" placeholder="Buscar institución…" />
          </FilterRow>
          <FilterRow label="Estudios / Carrera">
            <SearchableSelect options={facets.fields} value={filters.field} onChange={v => set('field', v)} emptyLabel="Todos los estudios" placeholder="Buscar carrera…" />
          </FilterRow>

          <div className="filter-section-title">Idiomas</div>
          <FilterRow label="Idioma nativo">
            <SearchableSelect options={facets.nativeLangs} value={filters.nativeLang} onChange={v => set('nativeLang', v)} emptyLabel="Cualquier idioma" placeholder="Buscar idioma…" />
          </FilterRow>
          {facets.secLangs.length > 0 && (
            <FilterRow label="Idioma secundario">
              <SearchableSelect options={facets.secLangs} value={filters.secLang} onChange={v => set('secLang', v)} emptyLabel="Cualquier idioma" placeholder="Buscar idioma…" />
            </FilterRow>
          )}

          <div className="filter-section-title">Tecnología</div>
          <FilterRow label="Stack tecnológico">
            <SearchableSelect options={facets.techs} value={filters.tech} onChange={v => set('tech', v)} emptyLabel="Cualquier tecnología" placeholder="Buscar tecnología…" />
          </FilterRow>
        </div>
      </aside>

      {/* ── Main results area ── */}
      <div className="search-main">
        <div className="search-main-header">
          <h2 className="search-title">Buscador</h2>
          <span className="search-count">{results.length} de {analyses.length} perfiles</span>
        </div>

        <div className="search-results">
          {results.length === 0 ? (
            <div className="search-empty">
              <div className="empty-radar" />
              <div>Sin resultados para los filtros aplicados.</div>
              <button className="clear-filters-btn" onClick={clearAll}>Limpiar filtros</button>
            </div>
          ) : (
            <div className="search-grid">
              {results.map(a => <PersonCard key={a.id} analysis={a} onSelect={onSelect} />)}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
