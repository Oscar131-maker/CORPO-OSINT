import { useMemo, useRef, useState, useEffect } from 'react'
import logoImg from '../assets/logotipo.png'
import { UserIcon, LayersIcon, PlusIcon, SheetIcon, CheckIcon, AlertIcon, PencilIcon, TrashIcon, SettingsIcon, FilterIcon, SearchIcon, XCircleIcon } from '../Icons'
import { CompanyGroup } from './CompanyGroup'
import { KebabMenu } from './KebabMenu'
import { formatDate } from '../utils'

const BULK_STATUS = { pending: 'En cola', running: 'Procesando', completed: 'Completado', failed: 'Errores', paused: 'Pausado' }

export function Sidebar({
  mode, setMode,
  analyses, activeId, onSelect,
  bulkJobs, activeBulkId, onSelectBulk,
  onRenameBulk, onRequestDeleteBulk,
  onOpenSettings, settingsActive,
  onNew, mobileOpen, onClose,
  onOpenSearch, searchActive,
}) {
  const [query, setQuery] = useState('')
  const [editingId, setEditingId] = useState(null)
  const [draftName, setDraftName] = useState('')
  const editInputRef = useRef(null)
  const [bulkDateFrom, setBulkDateFrom] = useState('')
  const [bulkDateTo, setBulkDateTo] = useState('')
  const [bulkActiveRange, setBulkActiveRange] = useState('')
  const [bulkQuery, setBulkQuery] = useState('')

  const applyBulkRange = (days) => {
    const now = new Date()
    const toVal = now.toISOString().slice(0,10)
    if (days === 0) {
      setBulkDateFrom(toVal); setBulkDateTo(toVal)
    } else if (days === -1) {
      const first = new Date(now.getFullYear(), now.getMonth(), 1)
      setBulkDateFrom(first.toISOString().slice(0,10)); setBulkDateTo(toVal)
    } else {
      const from = new Date(now); from.setDate(now.getDate() - days)
      setBulkDateFrom(from.toISOString().slice(0,10)); setBulkDateTo(toVal)
    }
  }
  const clearBulkDates = () => { setBulkDateFrom(''); setBulkDateTo(''); setBulkActiveRange('') }
  const clearBulkAll = () => { setBulkDateFrom(''); setBulkDateTo(''); setBulkActiveRange(''); setBulkQuery('') }

  // ── resizable width ──
  const MIN_W = 200, MAX_W = 480
  const [width, setWidth] = useState(() => {
    const saved = parseInt(localStorage.getItem('vincire_sidebar_width') || '', 10)
    return Number.isFinite(saved) ? Math.min(MAX_W, Math.max(MIN_W, saved)) : 240
  })
  const [resizing, setResizing] = useState(false)

  useEffect(() => {
    if (!resizing) return
    const onMove = (e) => {
      const w = Math.min(MAX_W, Math.max(MIN_W, e.clientX))
      setWidth(w)
    }
    const onUp = () => {
      setResizing(false)
      localStorage.setItem('vincire_sidebar_width', String(width))
    }
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [resizing, width])

  useEffect(() => {
    if (editingId && editInputRef.current) {
      editInputRef.current.focus()
      editInputRef.current.select()
    }
  }, [editingId])

  const beginEdit = (job) => {
    setEditingId(job.id)
    setDraftName(job.name || job.filename)
  }

  const commitEdit = (job) => {
    const name = draftName.trim()
    setEditingId(null)
    if (name && name !== (job.name || job.filename)) onRenameBulk(job.id, name)
  }

  const filteredBulkJobs = useMemo(() => {
    if (!bulkJobs) return []
    return bulkJobs.filter(job => {
      const t = new Date(job.created_at)
      if (bulkDateFrom) { const d = new Date(bulkDateFrom); d.setHours(0,0,0,0); if (t < d) return false }
      if (bulkDateTo) { const d = new Date(bulkDateTo); d.setHours(23,59,59,999); if (t > d) return false }
      if (bulkQuery.trim()) {
        const q = bulkQuery.trim().toLowerCase()
        const name = (job.name || job.filename || '').toLowerCase()
        const filename = (job.filename || '').toLowerCase()
        if (!name.includes(q) && !filename.includes(q)) return false
      }
      return true
    })
  }, [bulkJobs, bulkDateFrom, bulkDateTo, bulkQuery])

  const grouped = useMemo(() => {
    const filtered = analyses.filter(a => {
      const q = query.toLowerCase()
      return (
        a.person.fullname.toLowerCase().includes(q) ||
        a.person.company.toLowerCase().includes(q) ||
        a.domain.toLowerCase().includes(q) ||
        a.person.title.toLowerCase().includes(q) ||
        a.metadata?.tech_stack?.some(t => t.toLowerCase().includes(q))
      )
    })
    const map = {}
    for (const a of filtered) {
      const d = a.domain || 'Sin dominio'
      if (!map[d]) map[d] = []
      map[d].push(a)
    }
    return map
  }, [analyses, query])

  return (
    <aside className={`sidebar ${mobileOpen ? 'open' : ''} ${resizing ? 'resizing' : ''}`} style={{ width, minWidth: width }}>
      <div className="sidebar-header">
        <div className="logo">
          <img src={logoImg} alt="CORPO OSINT" className="sidebar-logo-img" />
        </div>
      </div>

      <div className="sidebar-tabs">
        <button className={`sidebar-tab ${mode === 'analysis' ? 'active' : ''}`} onClick={() => setMode('analysis')}>
          <UserIcon /> Análisis
        </button>
        <button className={`sidebar-tab ${mode === 'bulk' ? 'active' : ''}`} onClick={() => setMode('bulk')}>
          <LayersIcon /> Bulk
        </button>
      </div>

      <button className="sidebar-new-btn" onClick={onNew}>
        <PlusIcon /> {mode === 'bulk' ? 'Nuevo Bulk' : 'Nuevo Análisis'}
      </button>

      {mode === 'analysis' ? (
        <>
          <div className="search-box">
            <div className="search-input-wrapper" onClick={onOpenSearch} style={{ cursor: 'pointer' }}>
              <SearchIcon />
              <span className="search-input-placeholder">Buscar y filtrar perfiles…</span>
              <span className="search-input-shortcut">Filtros ›</span>
            </div>
          </div>
          <div className="history-list">
            {analyses.length === 0 ? (
              <div className="empty-state">
                <div className="empty-radar" />
                <div>Ningún análisis aún.</div>
                <div>Ejecuta tu primer pipeline.</div>
              </div>
            ) : Object.keys(grouped).length === 0 ? (
              <div className="empty-state">Sin coincidencias para "{query}"</div>
            ) : (
              Object.entries(grouped).map(([domain, contacts]) => (
                contacts.length > 1 ? (
                  <CompanyGroup key={domain} domain={domain} contacts={contacts} activeId={activeId} onSelect={id => { onSelect(id); onClose() }} />
                ) : (
                  <div key={domain} className="company-group">
                    {contacts.map(a => (
                      <div
                        key={a.id}
                        className={`history-item ${a.id === activeId ? 'active' : ''}`}
                        onClick={() => { onSelect(a.id); onClose() }}
                      >
                        <div className="history-name">{a.person.fullname}</div>
                        <div className="history-company">{a.person.title} · {a.person.company}</div>
                        <span className="history-domain">{a.domain}</span>
                        <div className="history-date">{formatDate(a.timestamp)}</div>
                      </div>
                    ))}
                  </div>
                )
              ))
            )}
          </div>
        </>
      ) : (
        <div className="history-list">
          {/* Bulk date filter */}
          {bulkJobs && bulkJobs.length > 0 && (
            <div className="sidebar-bulk-filter">
              <div className="sidebar-bulk-search">
                <SearchIcon />
                <input
                  type="text"
                  className="sidebar-bulk-search-input"
                  placeholder="Filtrar por nombre…"
                  value={bulkQuery}
                  onChange={e => setBulkQuery(e.target.value)}
                />
                {bulkQuery && (
                  <button className="sidebar-bulk-search-clear" onClick={() => setBulkQuery('')} title="Limpiar">
                    <XCircleIcon />
                  </button>
                )}
              </div>
              <div className="sidebar-bulk-quick">
                {[{l:'Hoy',d:0},{l:'7d',d:7},{l:'30d',d:30},{l:'Mes',d:-1}].map(r => (
                  <button
                    key={r.l}
                    className={`sidebar-bulk-quick-btn ${bulkActiveRange === r.l ? 'active' : ''}`}
                    onClick={() => { applyBulkRange(r.d); setBulkActiveRange(r.l) }}
                  >{r.l}</button>
                ))}
                {(bulkDateFrom || bulkDateTo) && (
                  <button className="sidebar-bulk-clear" onClick={clearBulkDates} title="Limpiar">
                    <XCircleIcon />
                  </button>
                )}
              </div>
              <div className="sidebar-bulk-dates">
                <input type="date" className="sidebar-bulk-date-input" value={bulkDateFrom}
                  onChange={e => { setBulkDateFrom(e.target.value); setBulkActiveRange('') }} />
                <span style={{color:'var(--text-muted)',fontSize:10}}>→</span>
                <input type="date" className="sidebar-bulk-date-input" value={bulkDateTo}
                  onChange={e => { setBulkDateTo(e.target.value); setBulkActiveRange('') }} />
              </div>
            </div>
          )}
          {(!bulkJobs || bulkJobs.length === 0) ? (
            <div className="empty-state">
              <div className="empty-radar" />
              <div>Sin procesos bulk.</div>
              <div>Sube un archivo para empezar.</div>
            </div>
          ) : filteredBulkJobs.length === 0 ? (
            <div className="empty-state">
              <div>Sin resultados.</div>
              <button className="ghost-btn" style={{marginTop:8,fontSize:11}} onClick={clearBulkAll}>Limpiar filtros</button>
            </div>
          ) : (
            filteredBulkJobs.map(job => (
              <div
                key={job.id}
                className={`history-item ${job.id === activeBulkId ? 'active' : ''}`}
                onClick={() => { if (editingId !== job.id) { onSelectBulk(job.id); onClose() } }}
              >
                <div className="history-item-top">
                  {editingId === job.id ? (
                    <input
                      ref={editInputRef}
                      className="inline-rename-input"
                      value={draftName}
                      onClick={e => e.stopPropagation()}
                      onChange={e => setDraftName(e.target.value)}
                      onKeyDown={e => {
                        if (e.key === 'Enter') commitEdit(job)
                        else if (e.key === 'Escape') setEditingId(null)
                      }}
                      onBlur={() => commitEdit(job)}
                    />
                  ) : (
                    <div className="history-name bulk-name"><SheetIcon /> {job.name || job.filename}</div>
                  )}
                  <KebabMenu
                    size="sm"
                    items={[
                      { label: 'Editar nombre', icon: <PencilIcon />, onClick: () => beginEdit(job) },
                      { label: 'Eliminar', icon: <TrashIcon />, danger: true, onClick: () => onRequestDeleteBulk(job) },
                    ]}
                  />
                </div>
                <div className="history-company">
                  {job.status === 'completed' && <CheckIcon />}
                  {job.status === 'failed' && <AlertIcon />}
                  {(job.status === 'running' || job.status === 'pending') && <span className="mini-spinner inline" />}
                  {' '}{BULK_STATUS[job.status] || job.status} · {job.completed_rows}/{job.total_rows}
                </div>
                <div className="history-date">{formatDate(job.created_at)}</div>
              </div>
            ))
          )}
        </div>
      )}

      <div className="sidebar-footer">
        <button
          className={`sidebar-footer-btn ${settingsActive ? 'active' : ''}`}
          onClick={() => { onOpenSettings(); onClose() }}
        >
          <SettingsIcon /> Settings
        </button>
      </div>

      <div
        className={`sidebar-resizer ${resizing ? 'active' : ''}`}
        onMouseDown={(e) => { e.preventDefault(); setResizing(true) }}
        title="Arrastra para ajustar el ancho"
      />
    </aside>
  )
}
