import { useRef, useState } from 'react'
import { UploadCloudIcon, SheetIcon, CheckIcon, AlertIcon, ChevronDownIcon, LinkedInIcon, GlobeIcon } from '../Icons'
import { bulkDetect, bulkStart } from '../api'

const ACCEPTED = ['.xlsx', '.csv', '.xls']

export function BulkUpload({ onStarted }) {
  const fileInput = useRef(null)
  const [dragOver, setDragOver] = useState(false)
  const [detecting, setDetecting] = useState(false)
  const [detection, setDetection] = useState(null)
  const [error, setError] = useState('')

  // mapping selections
  const [linkedinCol, setLinkedinCol] = useState('')
  const [websiteCol, setWebsiteCol] = useState('')

  // config
  const [advanced, setAdvanced] = useState(false)
  const [postsLimit, setPostsLimit] = useState(25)
  const [commentsLimit, setCommentsLimit] = useState(30)
  const [numResults, setNumResults] = useState(5)
  const [skipScrape, setSkipScrape] = useState(false)
  const [findEmails, setFindEmails] = useState(false)
  const [starting, setStarting] = useState(false)

  const handleFile = async (file) => {
    setError('')
    const name = (file?.name || '').toLowerCase()
    if (!ACCEPTED.some(ext => name.endsWith(ext))) {
      setError('Formato no soportado. Sube un archivo .xlsx o .csv')
      return
    }
    setDetecting(true)
    setDetection(null)
    try {
      const result = await bulkDetect(file)
      setDetection(result)
      setLinkedinCol(result.suggested_linkedin_column || '')
      setWebsiteCol(result.suggested_website_column || '')
    } catch (err) {
      setError(`No se pudo analizar el archivo: ${err.message}`)
    } finally {
      setDetecting(false)
    }
  }

  const onDrop = (e) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files?.[0]
    if (file) handleFile(file)
  }

  const handleStart = async () => {
    setError('')
    if (!linkedinCol) {
      setError('Debes seleccionar la columna de URL de LinkedIn.')
      return
    }
    setStarting(true)
    try {
      const job = await bulkStart({
        upload_id: detection.upload_id,
        filename: detection.filename,
        file_ext: detection.file_ext,
        linkedin_column: linkedinCol,
        website_column: websiteCol || null,
        config: { postsLimit, commentsLimit, numResults, skipScrape, findEmails },
      })
      onStarted(job)
    } catch (err) {
      setError(`No se pudo iniciar el procesamiento: ${err.message}`)
      setStarting(false)
    }
  }

  const reset = () => {
    setDetection(null)
    setError('')
    setLinkedinCol('')
    setWebsiteCol('')
  }

  return (
    <div className="bulk-panel">
      <div className="bulk-card">
        <div className="title-row">
          <div className="pulse-dot" />
          <h1 className="main-title">Análisis en Bulk</h1>
        </div>
        <div className="subtitle">Sube un .xlsx o .csv y procesa múltiples perfiles automáticamente</div>

        {!detection && (
          <div
            className={`dropzone ${dragOver ? 'drag-over' : ''} ${detecting ? 'loading' : ''}`}
            onDragOver={e => { e.preventDefault(); setDragOver(true) }}
            onDragLeave={() => setDragOver(false)}
            onDrop={onDrop}
            onClick={() => !detecting && fileInput.current?.click()}
          >
            <input
              ref={fileInput}
              type="file"
              accept=".xlsx,.csv,.xls"
              style={{ display: 'none' }}
              onChange={e => e.target.files?.[0] && handleFile(e.target.files[0])}
            />
            <UploadCloudIcon />
            {detecting ? (
              <>
                <div className="dropzone-title">Analizando archivo...</div>
                <div className="dropzone-hint">Detectando columnas inteligentemente</div>
              </>
            ) : (
              <>
                <div className="dropzone-title">Arrastra tu archivo aquí o haz clic</div>
                <div className="dropzone-hint">Formatos: .xlsx · .csv</div>
              </>
            )}
          </div>
        )}

        {detection && (
          <div className="bulk-mapping">
            <div className="bulk-file-row">
              <SheetIcon />
              <div className="bulk-file-info">
                <div className="bulk-file-name">{detection.filename}</div>
                <div className="bulk-file-meta">{detection.total_rows} filas · {detection.columns.length} columnas</div>
              </div>
              <button className="ghost-btn" onClick={reset}>Cambiar</button>
            </div>

            <div className="mapping-grid">
              <div className="mapping-field">
                <label className="form-label"><LinkedInIcon /> Columna de LinkedIn URL <span className="req">*</span></label>
                <select className="text-input" value={linkedinCol} onChange={e => setLinkedinCol(e.target.value)}>
                  <option value="">— Seleccionar —</option>
                  {detection.columns.map(c => {
                    const stat = detection.column_stats.find(s => s.name === c)
                    const pct = stat ? Math.round(stat.linkedin_score * 100) : 0
                    return <option key={c} value={c}>{c}{pct > 0 ? ` (${pct}% LinkedIn)` : ''}</option>
                  })}
                </select>
                {detection.suggested_linkedin_column && linkedinCol === detection.suggested_linkedin_column && (
                  <div className="detect-badge ok"><CheckIcon /> Detectada automáticamente</div>
                )}
              </div>

              <div className="mapping-field">
                <label className="form-label"><GlobeIcon /> Columna de Sitio Web <span className="opt">(opcional)</span></label>
                <select className="text-input" value={websiteCol} onChange={e => setWebsiteCol(e.target.value)}>
                  <option value="">— Ninguna —</option>
                  {detection.columns.map(c => {
                    const stat = detection.column_stats.find(s => s.name === c)
                    const pct = stat ? Math.round(stat.website_score * 100) : 0
                    return <option key={c} value={c}>{c}{pct > 0 ? ` (${pct}% web)` : ''}</option>
                  })}
                </select>
                {detection.suggested_website_column && websiteCol === detection.suggested_website_column && (
                  <div className="detect-badge ok"><CheckIcon /> Detectada automáticamente</div>
                )}
              </div>
            </div>

            {detection.preview?.length > 0 && (
              <div className="preview-wrapper">
                <div className="preview-label">Vista previa</div>
                <div className="preview-table-scroll">
                  <table className="preview-table">
                    <thead>
                      <tr>{detection.columns.map(c => (
                        <th key={c} className={c === linkedinCol ? 'col-linkedin' : c === websiteCol ? 'col-website' : ''}>{c}</th>
                      ))}</tr>
                    </thead>
                    <tbody>
                      {detection.preview.map((row, i) => (
                        <tr key={i}>{detection.columns.map(c => (
                          <td key={c} className={c === linkedinCol ? 'col-linkedin' : c === websiteCol ? 'col-website' : ''}>{row[c] || ''}</td>
                        ))}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="advanced-toggle" onClick={() => setAdvanced(a => !a)}>
              <span style={{ transform: advanced ? 'rotate(180deg)' : 'rotate(0)', transition: 'transform 0.2s' }}><ChevronDownIcon /></span>
              Configuración del pipeline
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
                <div className="option-group full">
                  <label>Search results per dork</label>
                  <input type="number" min={1} max={20} value={numResults} onChange={e => setNumResults(Number(e.target.value))} />
                </div>
                <div className="option-group toggle-row">
                  <label>Skip scraping</label>
                  <div className={`toggle ${skipScrape ? 'on' : ''}`} onClick={() => setSkipScrape(s => !s)}>
                    <div className="toggle-knob" />
                  </div>
                </div>
                <div className="option-group toggle-row">
                  <div className="toggle-label-group">
                    <label>Buscar correos</label>
                    <span className="toggle-hint">ZeroBounce (consume créditos)</span>
                  </div>
                  <div className={`toggle ${findEmails ? 'on' : ''}`} onClick={() => setFindEmails(e => !e)}>
                    <div className="toggle-knob" />
                  </div>
                </div>
              </div>
            )}

            <button className="primary-btn" onClick={handleStart} disabled={starting || !linkedinCol}>
              {starting ? 'Iniciando...' : `Procesar ${detection.total_rows} filas`}
            </button>
          </div>
        )}

        {error && <div className="error-msg"><AlertIcon /> {error}</div>}
      </div>
    </div>
  )
}
