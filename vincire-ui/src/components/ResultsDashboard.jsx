import { useState } from 'react'
import { EmailFinderWidget } from './EmailFinderWidget'
import { UserIcon, MessageIcon, FileTextIcon, GlobeIcon, BriefcaseIcon, BuildingIcon, TerminalIcon, CopyIcon, CheckIcon, DownloadIcon, MapPinIcon, GraduationCapIcon, PackageIcon, TagIcon, LayersIcon, LinkedInIcon, LanguageIcon } from '../Icons'
import { ReportCard } from './ReportCard'
import { OutreachPanel } from './OutreachPanel'
import { ApifyDataPanel } from './ApifyDataPanel'
import { formatDate, cleanCopyText, copyToClipboard, downloadText, slugify } from '../utils'

const SECTIONS = [
  { key: 'linkedin_profile', title: 'Perfil LinkedIn', icon: <UserIcon /> },
  { key: 'posts_analysis', title: 'Análisis de Posts', icon: <FileTextIcon /> },
  { key: 'comments_analysis', title: 'Análisis de Comentarios', icon: <MessageIcon /> },
  { key: 'osint_persona', title: 'OSINT Persona', icon: <GlobeIcon /> },
  { key: 'company_profile', title: 'Perfil Empresa + Tecnologías', icon: <BuildingIcon /> },
  { key: 'osint_empresa', title: 'OSINT Empresa', icon: <BriefcaseIcon /> },
]

function buildAllSectionsText(analysis) {
  return SECTIONS.map(s => {
    const content = analysis.sections[s.key] || 'Sin datos.'
    const sep = '='.repeat(60)
    return `${sep}\n${s.title.toUpperCase()}\n${sep}\n\n${cleanCopyText(content)}`
  }).join('\n\n\n')
}

export function ResultsDashboard({ analysis, onViewLogs, onNewAnalysis }) {
  const [copiedAll, setCopiedAll] = useState(false)

  const person = analysis.person || {}
  const tech = analysis.metadata?.tech_stack || person.technologies || []
  const city = person.city || ''
  const country = person.country || ''
  const location = [city, country].filter(Boolean).join(', ')
  const university = person.university || ''
  const sector = analysis.sector || 'Sin clasificar'
  const nativeLang = person.native_language || ''
  const secondaryLangs = person.secondary_languages || []
  const schools = person.schools || []
  const canonicalFields = person.canonical_fields || []

  const handleCopyAll = async () => {
    const text = buildAllSectionsText(analysis)
    await copyToClipboard(text)
    setCopiedAll(true)
    setTimeout(() => setCopiedAll(false), 1800)
  }

  const handleDownloadAll = () => {
    const text = buildAllSectionsText(analysis)
    const name = slugify(person.fullname || 'informe')
    const company = slugify(person.company || analysis.domain || 'empresa')
    const date = new Date().toISOString().slice(0, 10).replace(/-/g, '')
    downloadText(`${name}_${company}_${date}.txt`, text)
  }

  const [copiedUrl, setCopiedUrl] = useState(false)
  const pictureUrl = person.picture_url || ''
  const profileUrl = person.profile_url || analysis.linkedin_url || ''
  const proxyAvatarUrl = pictureUrl
    ? `http://localhost:8000/api/proxy/avatar?url=${encodeURIComponent(pictureUrl)}`
    : ''

  const handleCopyUrl = async () => {
    if (!profileUrl) return
    await copyToClipboard(profileUrl)
    setCopiedUrl(true)
    setTimeout(() => setCopiedUrl(false), 1800)
  }

  return (
    <div className="content">
      <div className="results-header">
        <div className="results-header-left">
          {proxyAvatarUrl && (
            <div className="results-avatar">
              <img
                src={proxyAvatarUrl}
                alt={person.fullname}
                className="results-avatar-img"
                onError={e => { e.currentTarget.style.display = 'none' }}
              />
            </div>
          )}
          <div className="results-title-block">
            <h1 className="results-name">{person.fullname}</h1>
            <div className="results-subtitle">{person.title} · {person.company}</div>
            {profileUrl && (
              <div className="results-linkedin-row">
                <LinkedInIcon />
                <input
                  className="results-linkedin-input"
                  type="text"
                  readOnly
                  value={profileUrl}
                />
                <button
                  className={`results-linkedin-copy ${copiedUrl ? 'copied' : ''}`}
                  onClick={handleCopyUrl}
                  title="Copiar URL de LinkedIn"
                >
                  {copiedUrl ? <CheckIcon /> : <CopyIcon />}
                </button>
              </div>
            )}
            {analysis.domain ? (
              <a
                className="domain-tag"
                href={person.company_website || `https://${analysis.domain}`}
                target="_blank"
                rel="noopener noreferrer"
              >
                <GlobeIcon /> {analysis.domain}
              </a>
            ) : null}
            <div className="history-date" style={{ marginTop: 6 }}>{formatDate(analysis.timestamp)}</div>
          </div>
        </div>
        <div className="results-actions">
          <button className="secondary-btn" onClick={onViewLogs}><TerminalIcon /> Ver Logs</button>
          <button className="secondary-btn" onClick={onNewAnalysis}>Nuevo Análisis</button>
        </div>
      </div>

      <div className="stat-strip">
        {person.title && (
          <div className="stat-chip"><TagIcon /> Cargo: <strong>{person.title}</strong></div>
        )}
        {location && (
          <div className="stat-chip"><MapPinIcon /> Ubicación: <strong>{location}</strong></div>
        )}
        <div className="stat-chip">Sector: <strong>{sector}</strong></div>
        {nativeLang && (
          <div className="stat-chip"><LanguageIcon /> Idioma nativo: <strong>{nativeLang}</strong></div>
        )}
        {secondaryLangs.length > 0 && (
          <div className="stat-chip stat-chip-tech">
            <LanguageIcon /> Otros idiomas:&nbsp;
            <span className="tech-list">
              {secondaryLangs.map((l, i) => <span key={i} className="tech-tag">{l}</span>)}
            </span>
          </div>
        )}
        {schools.length > 0 && (
          <div className="stat-chip stat-chip-tech">
            <GraduationCapIcon /> Universidad:&nbsp;
            <span className="tech-list">
              {schools.map((s, i) => <span key={i} className="tech-tag">{s}</span>)}
            </span>
          </div>
        )}
        {canonicalFields.length > 0 && (
          <div className="stat-chip stat-chip-tech">
            <GraduationCapIcon /> Estudios:&nbsp;
            <span className="tech-list">
              {canonicalFields.map((f, i) => <span key={i} className="tech-tag">{f}</span>)}
            </span>
          </div>
        )}
        {!schools.length && university && (
          <div className="stat-chip"><GraduationCapIcon /> Universidad: <strong>{university}</strong></div>
        )}
        {tech.length > 0 && (
          <div className="stat-chip stat-chip-tech">
            <PackageIcon /> Tech:&nbsp;
            <span className="tech-list">
              {tech.map((t, i) => <span key={i} className="tech-tag">{t}</span>)}
            </span>
          </div>
        )}
        <div className="stat-chip">Actividad: <strong>{analysis.metadata.posts_count} posts · {analysis.metadata.comments_count} comentarios</strong></div>
      </div>

      <EmailFinderWidget analysis={analysis} />

      <div className="report-grid-header">
        <div className="section-title" style={{ margin: 0 }}>Informes</div>
        <div className="report-grid-actions">
          <button className={`secondary-btn ${copiedAll ? 'copied-state' : ''}`} onClick={handleCopyAll}>
            {copiedAll ? <><CheckIcon /> ¡Copiado!</> : <><LayersIcon /> Copiar todo</>}
          </button>
          <button className="secondary-btn" onClick={handleDownloadAll}>
            <DownloadIcon /> Descargar todo (.txt)
          </button>
        </div>
      </div>

      <div className="report-grid">
        {SECTIONS.map(s => (
          <ReportCard
            key={s.key}
            title={s.title}
            icon={s.icon}
            content={analysis.sections[s.key] || 'Sin datos.'}
          />
        ))}
      </div>

      <ApifyDataPanel analysis={analysis} />

      <OutreachPanel analysis={analysis} />
    </div>
  )
}
