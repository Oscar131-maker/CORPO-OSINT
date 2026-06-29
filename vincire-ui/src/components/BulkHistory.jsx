import { useEffect, useRef, useState, useMemo } from 'react'
import { SheetIcon, GridIcon, CheckIcon, AlertIcon, ClockIcon, TrashIcon, PlusIcon, PencilIcon, XCircleIcon } from '../Icons'
import { bulkListJobs, bulkDownload, bulkDeleteJob, bulkRenameJob } from '../api'
import { formatDate } from '../utils'
import { KebabMenu } from './KebabMenu'
import { ConfirmModal } from './ConfirmModal'

const QUICK_RANGES = [
  { label: 'Hoy',       days: 0 },
  { label: 'Últ. 7 días', days: 7 },
  { label: 'Últ. 30 días', days: 30 },
  { label: 'Este mes',  days: -1 },
]

function startOfDay(d) {
  const r = new Date(d); r.setHours(0,0,0,0); return r
}
function endOfDay(d) {
  const r = new Date(d); r.setHours(23,59,59,999); return r
}
function toInputVal(d) {
  return d ? d.toISOString().slice(0,10) : ''
}

const STATUS_LABELS = {
  pending: 'En cola',
  running: 'Procesando',
  completed: 'Completado',
  failed: 'Con errores',
  paused: 'Pausado',
}

export function BulkHistory({ onOpenJob, onNewBulk, refreshSignal }) {
  const [jobs, setJobs] = useState([])
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState('')
  const [editingId, setEditingId] = useState(null)
  const [draftName, setDraftName] = useState('')
  const [pendingDelete, setPendingDelete] = useState(null)
  const editInputRef = useRef(null)
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [activeRange, setActiveRange] = useState('')

  const applyQuickRange = (range) => {
    const now = new Date()
    if (range.days === 0) {
      setDateFrom(toInputVal(startOfDay(now)))
      setDateTo(toInputVal(endOfDay(now)))
    } else if (range.days === -1) {
      const first = new Date(now.getFullYear(), now.getMonth(), 1)
      setDateFrom(toInputVal(first))
      setDateTo(toInputVal(now))
    } else {
      const from = new Date(now)
      from.setDate(now.getDate() - range.days)
      setDateFrom(toInputVal(from))
      setDateTo(toInputVal(now))
    }
    setActiveRange(range.label)
  }

  const clearDates = () => { setDateFrom(''); setDateTo(''); setActiveRange('') }

  const filteredJobs = useMemo(() => {
    if (!dateFrom && !dateTo) return jobs
    return jobs.filter(job => {
      const t = new Date(job.created_at)
      if (dateFrom && t < startOfDay(new Date(dateFrom))) return false
      if (dateTo && t > endOfDay(new Date(dateTo))) return false
      return true
    })
  }, [jobs, dateFrom, dateTo])

  const load = async () => {
    try {
      setJobs(await bulkListJobs() || [])
      setError('')
    } catch (err) {
      setError(`No se pudo cargar el historial bulk: ${err.message}`)
    }
  }

  useEffect(() => {
    load()
    const id = setInterval(load, 5000)  // keep running jobs fresh
    return () => clearInterval(id)
  }, [refreshSignal])

  useEffect(() => {
    if (editingId && editInputRef.current) { editInputRef.current.focus(); editInputRef.current.select() }
  }, [editingId])

  const beginEdit = (job) => { setEditingId(job.id); setDraftName(job.name || job.filename) }

  const commitEdit = async (job) => {
    const name = draftName.trim()
    setEditingId(null)
    if (!name || name === (job.name || job.filename)) return
    setJobs(prev => prev.map(j => j.id === job.id ? { ...j, name } : j))  // optimistic
    try { await bulkRenameJob(job.id, name) } catch (err) { setError(`No se pudo renombrar: ${err.message}`); load() }
  }

  const confirmDelete = async () => {
    const job = pendingDelete
    setPendingDelete(null)
    if (!job) return
    setJobs(prev => prev.filter(j => j.id !== job.id))  // optimistic
    try { await bulkDeleteJob(job.id) } catch (err) { setError(`No se pudo eliminar: ${err.message}`); load() }
  }

  const handleDownload = async (e, jobId, fmt) => {
    e.stopPropagation()
    setDownloading(`${jobId}-${fmt}`)
    try {
      await bulkDownload(jobId, fmt)
    } catch (err) {
      setError(`No se pudo descargar: ${err.message}`)
    } finally {
      setDownloading('')
    }
  }


  return (
    <div className="bulk-panel">
      <div className="bulk-card wide">
        <div className="bulk-progress-header">
          <div>
            <div className="title-row">
              <div className="pulse-dot" />
              <h1 className="main-title">Historial de Bulk</h1>
            </div>
            <div className="subtitle">Procesos masivos y descarga de resultados</div>
          </div>
          <button className="primary-btn compact" onClick={onNewBulk}><PlusIcon /> Nuevo Bulk</button>
        </div>

        {error && <div className="error-msg"><AlertIcon /> {error}</div>}

        {/* ── Date filter bar ── */}
        <div className="bulk-date-filter">
          <div className="bulk-date-quick">
            {QUICK_RANGES.map(r => (
              <button
                key={r.label}
                className={`bulk-date-quick-btn ${activeRange === r.label ? 'active' : ''}`}
                onClick={() => applyQuickRange(r)}
              >
                {r.label}
              </button>
            ))}
          </div>
          <div className="bulk-date-inputs">
            <input
              type="date"
              className="bulk-date-input"
              value={dateFrom}
              onChange={e => { setDateFrom(e.target.value); setActiveRange('') }}
              title="Desde"
            />
            <span className="bulk-date-sep">→</span>
            <input
              type="date"
              className="bulk-date-input"
              value={dateTo}
              onChange={e => { setDateTo(e.target.value); setActiveRange('') }}
              title="Hasta"
            />
            {(dateFrom || dateTo) && (
              <button className="bulk-date-clear" onClick={clearDates} title="Limpiar fechas">
                <XCircleIcon />
              </button>
            )}
          </div>
          {(dateFrom || dateTo) && (
            <div className="bulk-date-summary">
              {filteredJobs.length} de {jobs.length} procesos
            </div>
          )}
        </div>

        {jobs.length === 0 ? (
          <div className="empty-state large">
            <SheetIcon />
            <div>Aún no hay procesos en bulk.</div>
            <button className="secondary-btn" onClick={onNewBulk} style={{ marginTop: 16 }}><PlusIcon /> Crear el primero</button>
          </div>
        ) : filteredJobs.length === 0 ? (
          <div className="empty-state large">
            <div>Sin procesos en el rango seleccionado.</div>
            <button className="secondary-btn" onClick={clearDates} style={{ marginTop: 12 }}>Limpiar fechas</button>
          </div>
        ) : (
          <div className="bulk-job-list">
            {filteredJobs.map(job => {
              const processed = job.completed_rows + job.failed_rows + job.skipped_rows
              const pct = job.total_rows ? Math.round((processed / job.total_rows) * 100) : 0
              const isDone = job.status === 'completed' || job.status === 'failed'
              return (
                <div key={job.id} className="bulk-job-card" onClick={() => onOpenJob(job.id)}>
                  <div className="bulk-job-icon">
                    {job.status === 'completed' && <CheckIcon />}
                    {job.status === 'failed' && <AlertIcon />}
                    {(job.status === 'running' || job.status === 'pending') && <div className="mini-spinner" />}
                  </div>
                  <div className="bulk-job-info">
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
                      <div className="bulk-job-name">{job.name || job.filename}</div>
                    )}
                    <div className="bulk-job-meta">
                      <span className={`status-badge ${job.status}`}>{STATUS_LABELS[job.status] || job.status}</span>
                      <span>{job.completed_rows}/{job.total_rows} filas</span>
                      <span>{formatDate(job.created_at)}</span>
                    </div>
                    {!isDone && (
                      <div className="progress-bar-track mini">
                        <div className={`progress-bar-fill ${job.status}`} style={{ width: `${pct}%` }} />
                      </div>
                    )}
                  </div>
                  <div className="bulk-job-actions" onClick={e => e.stopPropagation()}>
                    {isDone && (
                      <>
                        <button className="ghost-btn sm" disabled={downloading} onClick={e => handleDownload(e, job.id, 'xlsx')} title="Descargar .xlsx">
                          <SheetIcon /> xlsx
                        </button>
                        <button className="ghost-btn sm" disabled={downloading} onClick={e => handleDownload(e, job.id, 'csv')} title="Descargar .csv">
                          <GridIcon /> csv
                        </button>
                      </>
                    )}
                    <KebabMenu
                      items={[
                        { label: 'Editar nombre', icon: <PencilIcon />, onClick: () => beginEdit(job) },
                        { label: 'Eliminar', icon: <TrashIcon />, danger: true, onClick: () => setPendingDelete(job) },
                      ]}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      <ConfirmModal
        open={!!pendingDelete}
        title="Eliminar proceso bulk"
        message={pendingDelete ? `¿Seguro que quieres eliminar "${pendingDelete.name || pendingDelete.filename}"? Los análisis individuales se conservan en el historial.` : ''}
        onConfirm={confirmDelete}
        onCancel={() => setPendingDelete(null)}
      />
    </div>
  )
}
