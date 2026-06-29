import { useEffect } from 'react'

const PHASES = [
  { key: 'p1', name: 'LinkedIn Extraction' },
  { key: 'p2', name: 'Profile Mapping' },
  { key: 'p3', name: 'Domain Discovery' },
  { key: 'p4', name: 'Company Intelligence' },
  { key: 'p5', name: 'OSINT Dorks' },
  { key: 'p6', name: 'AI Persona Analysis' },
  { key: 'p6b', name: 'LinkedIn Content Analysis' },
  { key: 'p7', name: 'AI Company Analysis' },
  { key: 'p8', name: 'Final Report' },
  { key: 'p9', name: 'Sales Reports' },
]

function StatusDot({ status }) {
  return <div className={`status-dot ${status || 'waiting'}`} />
}

function ProgressBar({ status }) {
  const progress = status === 'completed' ? 100 : status === 'active' ? 60 : 0
  return (
    <div className="progress-bar">
      <div className="progress-fill" style={{ width: `${progress}%` }} />
    </div>
  )
}

export function PipelineView({ status }) {
  const phases = status?.phases || PHASES.map((p, i) => ({ ...p, order: i + 1, status: 'waiting' }))
  const current = status?.current_phase

  return (
    <div className="pipeline-view">
      <div className="pipeline-header">
        <div className="pipeline-title">Pipeline en ejecución</div>
        <div className="pipeline-subtitle">{current ? `Fase activa: ${current}` : 'Iniciando...'}</div>
      </div>
      <div className="stepper">
        {phases.map(p => {
          const isActive = p.status === 'active'
          return (
            <div key={p.key} className={`phase-card ${isActive ? 'active' : ''}`}>
              {isActive && <div className="scan-line" />}
              <div className="phase-header">
                <div className="phase-number">{String(p.order).padStart(2, '0')}</div>
                <div className="phase-title">{p.name}</div>
              </div>
              <div className="phase-status">
                <StatusDot status={p.status} />
                <span>
                  {p.status === 'completed' && 'Completado'}
                  {p.status === 'active' && 'En progreso'}
                  {p.status === 'error' && 'Error'}
                  {p.status === 'waiting' && 'Esperando'}
                </span>
              </div>
              <ProgressBar status={p.status} />
            </div>
          )
        })}
      </div>
    </div>
  )
}
