import { useEffect, useRef, useState } from 'react'
import { TerminalIcon, CloseIcon, MaximizeIcon, MinimizeIcon } from '../Icons'

export function LogPanel({ logs, open, setOpen, minimized, setMinimized }) {
  const bodyRef = useRef(null)
  const [autoScroll, setAutoScroll] = useState(true)

  useEffect(() => {
    if (!autoScroll || !bodyRef.current) return
    bodyRef.current.scrollTop = bodyRef.current.scrollHeight
  }, [logs, open, minimized, autoScroll])

  const handleScroll = () => {
    const el = bodyRef.current
    if (!el) return
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 30
    setAutoScroll(nearBottom)
  }

  const lastLog = logs[logs.length - 1]

  return (
    <>
      <button className="log-toggle" onClick={() => setOpen(o => !o)} title="Ver logs">
        <TerminalIcon />
      </button>
      {open && (
        <div className={`log-panel ${minimized ? 'minimized' : ''}`}>
          <div className="log-header">
            <div className="log-title"><TerminalIcon /> Pipeline Logs</div>
            <div className="log-header-actions">
              <button className="icon-btn" onClick={() => setMinimized(m => !m)} title={minimized ? 'Maximizar' : 'Minimizar'}>
                {minimized ? <MaximizeIcon /> : <MinimizeIcon />}
              </button>
              <button className="icon-btn" onClick={() => setOpen(false)} title="Cerrar"><CloseIcon /></button>
            </div>
          </div>
          {!minimized && (
            <div className="log-body" ref={bodyRef} onScroll={handleScroll}>
              {logs.map((log, i) => (
                <div key={i} className={`log-line log-level-${(log.level || 'info').toLowerCase()}`}>
                  <span className="log-timestamp">{new Date(log.timestamp).toLocaleTimeString('es-ES')}</span>
                  <span>[{log.level}]</span> {log.message}
                </div>
              ))}
              {!autoScroll && (
                <button className="ghost-btn" style={{ marginTop: 8 }} onClick={() => setAutoScroll(true)}>Scroll to bottom</button>
              )}
            </div>
          )}
        </div>
      )}
      {!open && lastLog && (
        <div className="log-last-line">
          [{lastLog.level}] {lastLog.message}
        </div>
      )}
    </>
  )
}
