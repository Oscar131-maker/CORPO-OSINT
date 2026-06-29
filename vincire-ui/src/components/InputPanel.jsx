import { useState } from 'react'
import { ChevronDownIcon } from '../Icons'

export function InputPanel({ onSubmit, loading }) {
  const [linkedinUrl, setLinkedinUrl] = useState('')
  const [domain, setDomain] = useState('')
  const [advanced, setAdvanced] = useState(false)
  const [postsLimit, setPostsLimit] = useState(25)
  const [commentsLimit, setCommentsLimit] = useState(30)
  const [numResults, setNumResults] = useState(5)
  const [skipScrape, setSkipScrape] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = () => {
    setError('')
    if (!linkedinUrl.trim()) {
      setError('La URL de LinkedIn es obligatoria.')
      return
    }
    if (!linkedinUrl.includes('linkedin.com/in/')) {
      setError('Introduce una URL de perfil de LinkedIn válida.')
      return
    }
    onSubmit({ linkedinUrl: linkedinUrl.trim(), domain: domain.trim(), postsLimit, commentsLimit, numResults, skipScrape })
  }

  return (
    <div className="input-panel">
      <div className="input-card">
        <div className="title-row">
          <div className="pulse-dot" />
          <h1 className="main-title">Vincire Intelligence</h1>
        </div>
        <div className="subtitle">Inteligencia OSINT para prospección B2B</div>

        <div className="form-group">
          <label className="form-label">LinkedIn Profile URL</label>
          <input
            className="text-input"
            placeholder="https://www.linkedin.com/in/username/"
            value={linkedinUrl}
            onChange={e => setLinkedinUrl(e.target.value)}
          />
        </div>

        <div className="form-group">
          <label className="form-label">Company Domain (optional)</label>
          <input
            className="text-input"
            placeholder="empresa.com · opcional"
            value={domain}
            onChange={e => setDomain(e.target.value)}
          />
        </div>

        <div className="advanced-toggle" onClick={() => setAdvanced(a => !a)}>
          <span style={{ transform: advanced ? 'rotate(180deg)' : 'rotate(0)', transition: 'transform 0.2s' }}><ChevronDownIcon /></span>
          Opciones avanzadas
        </div>

        {advanced && (
          <div className="advanced-options">
            <div className="option-group">
              <label>Posts limit</label>
              <input type="number" min={0} max={100} value={postsLimit} onChange={e => setPostsLimit(Number(e.target.value))} />
            </div>
            <div className="option-group">
              <label>Comments limit</label>
              <input type="number" min={0} max={100} value={commentsLimit} onChange={e => setCommentsLimit(Number(e.target.value))} />
            </div>
            <div className="option-group">
              <label>Search results per dork</label>
              <input type="number" min={1} max={20} value={numResults} onChange={e => setNumResults(Number(e.target.value))} />
            </div>
            <div className="option-group full toggle-row">
              <label>Skip scraping</label>
              <div className={`toggle ${skipScrape ? 'on' : ''}`} onClick={() => setSkipScrape(s => !s)}>
                <div className="toggle-knob" />
              </div>
            </div>
          </div>
        )}

        <button className="primary-btn" onClick={handleSubmit} disabled={loading}>
          {loading ? 'Iniciando...' : 'Ejecutar Pipeline'}
        </button>

        {error && <div className="error-msg">{error}</div>}
      </div>
    </div>
  )
}
