import { useEffect, useState, useCallback, useRef } from 'react'
import { LoginView } from './components/LoginView'
import { isAuthenticated, registerLogoutCallback, clearToken } from './auth'
import { Sidebar } from './components/Sidebar'
import { InputPanel } from './components/InputPanel'
import { PipelineView } from './components/PipelineView'
import { ResultsDashboard } from './components/ResultsDashboard'
import { LogPanel } from './components/LogPanel'
import { BulkUpload } from './components/BulkUpload'
import { BulkProgress } from './components/BulkProgress'
import { BulkHistory } from './components/BulkHistory'
import { SettingsView } from './components/SettingsView'
import { SearchView } from './components/SearchView'
import { ConfirmModal } from './components/ConfirmModal'
import { MenuIcon } from './Icons'
import { loadAnalyses, addAnalysis } from './store'
import { startPipeline, getPipelineStatus, getPipelineReport, generateColdEmail, generateLinkedIn, bulkListJobs, getAnalysis, bulkRenameJob, bulkDeleteJob, getPipelineApifyRaw } from './api'

const VIEWS = { INPUT: 'input', PIPELINE: 'pipeline', RESULTS: 'results', SEARCH: 'search' }
const BULK_VIEWS = { HISTORY: 'bulk_history', UPLOAD: 'bulk_upload', PROGRESS: 'bulk_progress' }

function buildAnalysis(runId, input, report, coldEmail, linkedin, logs, apifyRaw) {
  return {
    run_id: runId,
    linkedin_url: input.linkedinUrl,
    domain: report.domain || input.domain || 'Sin dominio',
    person: report.person,
    sections: report.sections,
    cold_email_report: coldEmail,
    linkedin_report: linkedin,
    metadata: {
      tech_stack: report.metadata.tech_stack || [],
      sitemap_count: report.metadata.sitemap_count || 0,
      posts_count: report.metadata.posts_count || 0,
      comments_count: report.metadata.comments_count || 0,
      cost_report: report.metadata.cost_report || '',
    },
    sector: report.sector || null,
    logs: logs || [],
    apify_raw: apifyRaw || null,
  }
}

function AppContent() {
  const [analyses, setAnalyses] = useState([])
  const [view, setView] = useState(VIEWS.INPUT)
  const [activeId, setActiveId] = useState(null)
  const [runId, setRunId] = useState(null)
  const [status, setStatus] = useState(null)
  const [logs, setLogs] = useState([])
  const [logOpen, setLogOpen] = useState(false)
  const [logMinimized, setLogMinimized] = useState(false)
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const pollRef = useRef(null)

  // ── bulk mode state ──
  const [mode, setMode] = useState('analysis')
  const [bulkView, setBulkView] = useState(BULK_VIEWS.HISTORY)
  const [bulkJobs, setBulkJobs] = useState([])
  const [activeBulkId, setActiveBulkId] = useState(null)
  const [pendingDeleteBulk, setPendingDeleteBulk] = useState(null)

  // ── settings ──
  const [settingsOpen, setSettingsOpen] = useState(false)

  const activeAnalysis = analyses.find(a => a.id === activeId) || null

  const refreshAnalyses = useCallback(async () => {
    try {
      const data = await loadAnalyses()
      setAnalyses(data || [])
    } catch (err) {
      setError('No se pudo cargar el historial. ¿Está corriendo el backend?')
      setAnalyses([])
    }
  }, [])

  const refreshBulkJobs = useCallback(async () => {
    try {
      setBulkJobs(await bulkListJobs() || [])
    } catch {
      setBulkJobs([])
    }
  }, [])

  useEffect(() => {
    refreshAnalyses()
    refreshBulkJobs()
  }, [refreshAnalyses, refreshBulkJobs])

  // keep bulk job list fresh while in bulk mode
  useEffect(() => {
    if (mode !== 'bulk') return
    const id = setInterval(refreshBulkJobs, 4000)
    return () => clearInterval(id)
  }, [mode, refreshBulkJobs])

  const startPoll = useCallback((id, input) => {
    if (pollRef.current) clearInterval(pollRef.current)
    pollRef.current = setInterval(async () => {
      try {
        const s = await getPipelineStatus(id)
        setStatus(s)
        setLogs(s.logs || [])
        if (s.status === 'completed') {
          clearInterval(pollRef.current)
          pollRef.current = null
          const report = await getPipelineReport(id)
          const [cold, linkedin, apifyRaw] = await Promise.all([
            generateColdEmail(id),
            generateLinkedIn(id),
            getPipelineApifyRaw(id).catch(() => null),
          ])
          const finalLogs = (await getPipelineStatus(id)).logs || []
          const analysis = buildAnalysis(id, input, report, cold.report, linkedin.report, finalLogs, apifyRaw)
          const saved = await addAnalysis(analysis)
          await refreshAnalyses()
          setActiveId(saved.id)
          setView(VIEWS.RESULTS)
          setLogOpen(false)
          setLoading(false)
        }
        if (s.status === 'error') {
          clearInterval(pollRef.current)
          pollRef.current = null
          setLoading(false)
        }
      } catch (err) {
        setLogs(l => [...l, { level: 'ERROR', message: err.message, timestamp: new Date().toISOString() }])
      }
    }, 2000)
  }, [refreshAnalyses])

  useEffect(() => {
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
  }, [])

  const handleSubmit = async (input) => {
    setLoading(true)
    setError('')
    setLogOpen(true)
    setLogMinimized(false)
    setView(VIEWS.PIPELINE)
    try {
      const { run_id } = await startPipeline(input)
      setRunId(run_id)
      setStatus({ status: 'running', current_phase: 'LinkedIn Extraction', phases: [], logs: [] })
      setLogs([{ level: 'INFO', message: 'Pipeline iniciado.', timestamp: new Date().toISOString() }])
      startPoll(run_id, input)
    } catch (err) {
      setError('No se pudo iniciar el pipeline. ¿Está corriendo el backend?')
      setLogs([{ level: 'ERROR', message: err.message, timestamp: new Date().toISOString() }])
      setLoading(false)
    }
  }

  const handleSelect = (id) => {
    setSettingsOpen(false)
    setMode('analysis')
    setActiveId(id)
    setView(VIEWS.RESULTS)
    setMobileSidebarOpen(false)
    const found = analyses.find(a => a.id === id)
    if (found?.logs?.length > 0) setLogs(found.logs)
  }

  const handleNew = () => {
    setSettingsOpen(false)
    if (mode === 'bulk') {
      setActiveBulkId(null)
      setBulkView(BULK_VIEWS.UPLOAD)
      setMobileSidebarOpen(false)
      return
    }
    setActiveId(null)
    setRunId(null)
    setStatus(null)
    setLogs([])
    setError('')
    setView(VIEWS.INPUT)
  }

  // ── bulk handlers ──
  const handleBulkStarted = (job) => {
    setSettingsOpen(false)
    setActiveBulkId(job.id)
    setBulkView(BULK_VIEWS.PROGRESS)
    refreshBulkJobs()
  }

  const handleSelectBulk = (jobId) => {
    setSettingsOpen(false)
    setActiveBulkId(jobId)
    setBulkView(BULK_VIEWS.PROGRESS)
    setMobileSidebarOpen(false)
  }

  const handleRenameBulk = async (jobId, name) => {
    setBulkJobs(prev => prev.map(j => j.id === jobId ? { ...j, name } : j))  // optimistic
    try {
      await bulkRenameJob(jobId, name)
    } catch (err) {
      refreshBulkJobs()
    }
  }

  const confirmDeleteBulk = async () => {
    const job = pendingDeleteBulk
    setPendingDeleteBulk(null)
    if (!job) return
    setBulkJobs(prev => prev.filter(j => j.id !== job.id))  // optimistic
    if (activeBulkId === job.id) { setActiveBulkId(null); setBulkView(BULK_VIEWS.HISTORY) }
    try {
      await bulkDeleteJob(job.id)
    } catch (err) {
      refreshBulkJobs()
    }
  }

  const handleOpenSettings = () => {
    setSettingsOpen(true)
    setActiveId(null)
    setActiveBulkId(null)
  }

  // open a single analysis (from a bulk row) — fetch if not in local list
  const handleOpenAnalysisFromBulk = async (analysisId) => {
    let found = analyses.find(a => a.id === analysisId)
    if (!found) {
      try {
        found = await getAnalysis(analysisId)
        setAnalyses(prev => prev.some(a => a.id === found.id) ? prev : [found, ...prev])
      } catch {
        return
      }
    }
    setSettingsOpen(false)
    setMode('analysis')
    setActiveId(analysisId)
    setView(VIEWS.RESULTS)
    if (found?.logs?.length > 0) setLogs(found.logs)
  }

  const handleSetMode = (m) => {
    setSettingsOpen(false)
    setMode(m)
    setMobileSidebarOpen(false)
    if (m === 'bulk' && !activeBulkId) setBulkView(BULK_VIEWS.HISTORY)
  }

  const renderBulk = () => {
    if (bulkView === BULK_VIEWS.UPLOAD) {
      return <BulkUpload onStarted={handleBulkStarted} />
    }
    if (bulkView === BULK_VIEWS.PROGRESS && activeBulkId) {
      return <BulkProgress jobId={activeBulkId} onOpenAnalysis={handleOpenAnalysisFromBulk} />
    }
    return (
      <BulkHistory
        onOpenJob={handleSelectBulk}
        onNewBulk={() => { setActiveBulkId(null); setBulkView(BULK_VIEWS.UPLOAD) }}
        refreshSignal={bulkJobs.length}
      />
    )
  }

  const renderMain = () => {
    if (settingsOpen) return <SettingsView />
    if (view === VIEWS.SEARCH) return <SearchView analyses={analyses} onSelect={id => { setActiveId(id); setView(VIEWS.RESULTS) }} />
    if (mode === 'bulk') return renderBulk()
    if (error && view === VIEWS.INPUT) {
      return (
        <div className="input-panel">
          <div className="input-card">
            <div className="error-msg">{error}</div>
            <button className="primary-btn" style={{ marginTop: 20 }} onClick={handleNew}>Reintentar</button>
          </div>
        </div>
      )
    }
    if (view === VIEWS.INPUT) return <InputPanel onSubmit={handleSubmit} loading={loading} />
    if (view === VIEWS.PIPELINE) return <PipelineView status={status} />
    if (view === VIEWS.RESULTS && activeAnalysis) return <ResultsDashboard analysis={activeAnalysis} onViewLogs={() => setLogOpen(true)} onNewAnalysis={handleNew} />
    return <InputPanel onSubmit={handleSubmit} loading={loading} />
  }

  return (
    <div className="app">
      <button className="mobile-menu-btn" onClick={() => setMobileSidebarOpen(o => !o)}><MenuIcon /></button>

      <Sidebar
        mode={mode}
        setMode={handleSetMode}
        analyses={analyses}
        activeId={activeId}
        onSelect={handleSelect}
        bulkJobs={bulkJobs}
        activeBulkId={activeBulkId}
        onSelectBulk={handleSelectBulk}
        onRenameBulk={handleRenameBulk}
        onRequestDeleteBulk={setPendingDeleteBulk}
        onOpenSettings={handleOpenSettings}
        settingsActive={settingsOpen}
        onNew={handleNew}
        mobileOpen={mobileSidebarOpen}
        onClose={() => setMobileSidebarOpen(false)}
        onOpenSearch={() => { setSettingsOpen(false); setView(VIEWS.SEARCH); setMobileSidebarOpen(false) }}
        searchActive={view === VIEWS.SEARCH && !settingsOpen}
      />
      <main className="main">
        {renderMain()}
      </main>
      <LogPanel
        logs={logs}
        open={logOpen}
        setOpen={setLogOpen}
        minimized={logMinimized}
        setMinimized={setLogMinimized}
      />
      <ConfirmModal
        open={!!pendingDeleteBulk}
        title="Eliminar proceso bulk"
        message={pendingDeleteBulk ? `¿Seguro que quieres eliminar "${pendingDeleteBulk.name || pendingDeleteBulk.filename}"? Los análisis individuales se conservan en el historial.` : ''}
        onConfirm={confirmDeleteBulk}
        onCancel={() => setPendingDeleteBulk(null)}
      />
    </div>
  )
}

export default function App() {
  const [authed, setAuthed] = useState(() => isAuthenticated())

  useEffect(() => {
    registerLogoutCallback(() => setAuthed(false))
    const id = setInterval(() => {
      if (!isAuthenticated()) setAuthed(false)
    }, 60_000)
    return () => clearInterval(id)
  }, [])

  if (!authed) return <LoginView onAuthenticated={() => setAuthed(true)} />
  return <AppContent />
}
