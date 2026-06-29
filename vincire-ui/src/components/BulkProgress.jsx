import { useEffect, useRef, useState } from 'react'
import { ClockIcon, CheckIcon, AlertIcon, DownloadIcon, SheetIcon, GridIcon, LinkedInIcon } from '../Icons'
import { bulkJobDetail, bulkDownload, bulkLiveLogs } from '../api'
import { formatDuration } from '../utils'

const PHASE_NAMES = {
  p1: 'LinkedIn', p2: 'Mapeo', p3: 'Dominio', p4: 'Empresa',
  p5: 'OSINT', p6: 'Persona IA', p6b: 'Posts IA', p7: 'Empresa IA',
  p8: 'Reporte', p9: 'Ventas',
}

const LOG_COLORS = { ERROR: '#ff4d6a', WARNING: '#f0b429', INFO: '#a0aec0', DEBUG: '#718096' }

const STATUS_LABELS = {
  pending: 'En cola',
  running: 'Procesando',
  completed: 'Completado',
  failed: 'Con errores',
  paused: 'Pausado',
}

export function BulkProgress({ jobId, onOpenAnalysis, onViewHistory }) {
  const [job, setJob] = useState(null)
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState('')
  const [liveState, setLiveState] = useState(null)   // {logs, phases, current_phase, row_index}
  const [logsOpen, setLogsOpen] = useState(true)
  const pollRef = useRef(null)
  const logsPollRef = useRef(null)
  const logsEndRef = useRef(null)

  // ── job polling ──
  useEffect(() => {
    let cancelled = false
    const poll = async () => {
      try {
        const data = await bulkJobDetail(jobId)
        if (cancelled) return
        setJob(data)
        setError('')
        if (data.status === 'completed' || data.status === 'failed') {
          clearInterval(pollRef.current)
          clearInterval(logsPollRef.current)
          setLiveState(null)
        }
      } catch (err) {
        if (!cancelled) setError(err.message)
      }
    }
    poll()
    pollRef.current = setInterval(poll, 3000)
    return () => { cancelled = true; clearInterval(pollRef.current) }
  }, [jobId])

  // ── live logs polling ──
  useEffect(() => {
    let cancelled = false
    const pollLogs = async () => {
      try {
        const data = await bulkLiveLogs(jobId)
        if (cancelled) return
        if (data.status !== 'idle' || data.logs?.length > 0) {
          setLiveState(data)
        }
      } catch { /* silent */ }
    }
    pollLogs()
    logsPollRef.current = setInterval(pollLogs, 1500)
    return () => { cancelled = true; clearInterval(logsPollRef.current) }
  }, [jobId])

  // ── auto-scroll logs ──
  useEffect(() => {
    if (logsOpen && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: 'smooth' })
    }
  }, [liveState?.logs?.length, logsOpen])

  if (!job) {
    return (
      <div className="bulk-panel">
        <div className="bulk-card">
          {error ? <div className="error-msg"><AlertIcon /> {error}</div> : <div className="subtitle">Cargando job...</div>}
        </div>
      </div>
    )
  }

  const processed = job.completed_rows + job.failed_rows + job.skipped_rows
  const pct = job.total_rows ? Math.round((processed / job.total_rows) * 100) : 0
  const isDone = job.status === 'completed' || job.status === 'failed'

  const activeRowIndex = liveState?.row_index ?? null
  const currentPhase = liveState?.current_phase || null
  const livePhases = liveState?.phases || []
  const liveLogs = liveState?.logs || []
  const hasLive = !isDone && liveLogs.length > 0

  const handleDownload = async (fmt) => {
    setDownloading(fmt)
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
              <div className={`pulse-dot ${isDone ? 'done' : ''}`} />
              <h1 className="main-title">{job.name || job.filename}</h1>
            </div>
            <div className="subtitle">
              <span className={`status-badge ${job.status}`}>{STATUS_LABELS[job.status] || job.status}</span>
              {' · '}{job.total_rows} filas
            </div>
          </div>
          {isDone && (
            <div className="bulk-download-actions">
              <button className="secondary-btn" disabled={downloading} onClick={() => handleDownload('xlsx')}>
                <SheetIcon /> {downloading === 'xlsx' ? 'Generando...' : 'Descargar .xlsx'}
              </button>
              <button className="secondary-btn" disabled={downloading} onClick={() => handleDownload('csv')}>
                <GridIcon /> {downloading === 'csv' ? 'Generando...' : 'Descargar .csv'}
              </button>
            </div>
          )}
        </div>

        <div className="progress-bar-wrapper">
          <div className="progress-bar-track">
            <div className={`progress-bar-fill ${job.status}`} style={{ width: `${pct}%` }} />
          </div>
          <div className="progress-bar-label">{processed} / {job.total_rows} · {pct}%</div>
        </div>

        <div className="bulk-stats-row">
          <div className="bulk-stat ok"><CheckIcon /> <strong>{job.completed_rows}</strong> completadas</div>
          {job.failed_rows > 0 && <div className="bulk-stat err"><AlertIcon /> <strong>{job.failed_rows}</strong> fallidas</div>}
          {job.skipped_rows > 0 && <div className="bulk-stat warn"><strong>{job.skipped_rows}</strong> omitidas</div>}
          {!isDone && (
            <div className="bulk-stat eta"><ClockIcon /> {job.eta_seconds != null ? `~${formatDuration(job.eta_seconds)} restante` : 'Calculando...'}</div>
          )}
          {job.avg_row_seconds != null && <div className="bulk-stat muted">~{formatDuration(job.avg_row_seconds)}/fila</div>}
        </div>

        {!isDone && (
          <div className="bulk-resilience-note">
            <ClockIcon /> El proceso continúa en el servidor aunque cierres esta página. Puedes volver a esta pantalla desde el historial de bulk.
          </div>
        )}

        {/* ── Live log panel ── */}
        {!isDone && (
          <div className={`live-logs-panel ${logsOpen ? 'open' : 'collapsed'}`}>
            <button className="live-logs-header" onClick={() => setLogsOpen(o => !o)}>
              <div className="live-logs-title">
                {hasLive && <span className="live-dot" />}
                <span>{hasLive ? `Logs en vivo${activeRowIndex != null ? ` · fila ${activeRowIndex + 1}` : ''}` : 'Logs en vivo'}</span>
                {currentPhase && <span className="live-phase-badge">{currentPhase}</span>}
              </div>
              <span className="live-logs-chevron">{logsOpen ? '▲' : '▼'}</span>
            </button>

            {logsOpen && (
              <div className="live-logs-body">
                {/* phases mini-bar */}
                {livePhases.length > 0 && (
                  <div className="live-phases-bar">
                    {livePhases.map(ph => (
                      <div key={ph.key} className={`live-phase-dot ${ph.status}`} title={PHASE_NAMES[ph.key] || ph.name}>
                        <div className="live-phase-label">{PHASE_NAMES[ph.key] || ph.key}</div>
                      </div>
                    ))}
                  </div>
                )}

                {/* log lines */}
                <div className="live-logs-lines">
                  {liveLogs.length === 0 ? (
                    <div className="live-log-waiting"><span className="mini-spinner inline" /> Esperando inicio del pipeline...</div>
                  ) : (
                    liveLogs.map((log, i) => (
                      <div key={i} className="live-log-line">
                        <span className="live-log-level" style={{ color: LOG_COLORS[log.level] || LOG_COLORS.INFO }}>{log.level}</span>
                        <span className="live-log-msg">{log.message}</span>
                      </div>
                    ))
                  )}
                  <div ref={logsEndRef} />
                </div>
              </div>
            )}
          </div>
        )}

        <div className="bulk-rows-list">
          {(job.rows || []).map((row) => (
            <div key={row.index} className={`bulk-row-item ${row.status}`}>
              <div className="bulk-row-icon">
                {row.status === 'completed' && <CheckIcon />}
                {row.status === 'failed' && <AlertIcon />}
                {row.status === 'running' && <div className="mini-spinner" />}
                {row.status === 'skipped' && <AlertIcon />}
                {row.status === 'pending' && <ClockIcon />}
              </div>
              <div className="bulk-row-main">
                <div className="bulk-row-url">{row.linkedin_url || '(sin URL)'}</div>
                {row.error && <div className="bulk-row-error">{row.error}</div>}
                {row.domain && <div className="bulk-row-domain">{row.domain}</div>}
              </div>
              <div className="bulk-row-side">
                {row.duration != null && <span className="bulk-row-duration">{formatDuration(row.duration)}</span>}
                {row.analysis_id && (
                  <button className="ghost-btn sm" onClick={() => onOpenAnalysis(row.analysis_id)}>Ver</button>
                )}
              </div>
            </div>
          ))}
        </div>

        {error && <div className="error-msg"><AlertIcon /> {error}</div>}
      </div>
    </div>
  )
}
