import { useState } from 'react'
import { EmailIcon, ShieldCheckIcon, CheckIcon, AlertIcon, CopyIcon } from '../Icons'
import { findEmail } from '../api'
import { copyToClipboard } from '../utils'

const ZB_STATUS_LABEL = {
  valid: { text: 'Válido', color: 'var(--success)' },
  invalid: { text: 'Inválido', color: 'var(--error)' },
  catch_all: { text: 'Catch-all', color: 'var(--warning)' },
  'catch-all': { text: 'Catch-all (estimado)', color: 'var(--warning)' },
  unknown: { text: 'Desconocido', color: 'var(--text-muted)' },
  spamtrap: { text: 'Spam trap', color: 'var(--error)' },
  abuse: { text: 'Abuso', color: 'var(--error)' },
  do_not_mail: { text: 'No enviar', color: 'var(--error)' },
  not_found: { text: 'No encontrado', color: 'var(--text-muted)' },
  not_validated: { text: 'No validado', color: 'var(--text-muted)' },
}

const CONFIDENCE_LABEL = {
  high: 'alta',
  medium: 'media',
  low: 'baja',
  unknown: 'desconocida',
  undetermined: 'indeterminada',
}

export function EmailFinderWidget({ analysis, onEmailFound }) {
  const person = analysis?.person || {}
  const existingEmail = person.validated_email
  const existingResult = person.email_finder_result

  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(existingResult || null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [showDetails, setShowDetails] = useState(false)

  const email = result?.email || existingEmail || null
  const zbStatus = result?.status || (existingResult?.status)
  const statusInfo = ZB_STATUS_LABEL[zbStatus] || ZB_STATUS_LABEL['not_validated']

  const domain = analysis?.domain || ''
  const firstName = person.firstName || person.fullname?.split(' ')[0] || ''
  const lastName = person.lastName || person.fullname?.split(' ').slice(1).join(' ') || ''

  const handleFind = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await findEmail(analysis.id)
      setResult(res)
      if (res.email && onEmailFound) onEmailFound(res.email)
    } catch (err) {
      setError(err.message || 'Error al buscar el correo electrónico')
    } finally {
      setLoading(false)
    }
  }

  const handleCopy = async () => {
    if (!email) return
    await copyToClipboard(email)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="email-finder-widget">
      <div className="email-finder-header">
        <div className="email-finder-title">
          <EmailIcon />
          <span>Correo Electrónico Corporativo</span>
        </div>
        {!email && !loading && (
          <button
            className="email-finder-btn"
            onClick={handleFind}
            disabled={!domain || !firstName}
            title={!domain ? 'No hay dominio disponible' : !firstName ? 'No hay nombre disponible' : ''}
          >
            <ShieldCheckIcon /> Buscar correo
          </button>
        )}
        {email && (
          <button className="email-finder-btn ghost" onClick={handleFind} disabled={loading}>
            {loading ? 'Buscando…' : '↻ Re-buscar'}
          </button>
        )}
      </div>

      {loading && (
        <div className="email-finder-loading">
          <div className="mini-spinner" />
          <span>Generando combinaciones y validando con ZeroBounce…</span>
        </div>
      )}

      {error && !loading && (
        <div className="email-finder-error"><AlertIcon /> {error}</div>
      )}

      {!loading && email && (
        <div className="email-finder-result">
          <div className="email-finder-email-row">
            <span className="email-finder-email">{email}</span>
            <button className="email-finder-copy" onClick={handleCopy} title="Copiar">
              {copied ? <CheckIcon /> : <CopyIcon />}
            </button>
          </div>
          <div className="email-finder-meta">
            <span className="email-finder-badge" style={{ color: statusInfo.color }}>
              ● {statusInfo.text}
            </span>
            {result?.pattern && (
              <span className="email-finder-pattern">patrón: {result.pattern}</span>
            )}
            {result?.sub_status === 'best_guess' && (
              <span className="email-finder-pattern">estimación</span>
            )}
            {result?.confidence && (
              <span className="email-finder-pattern">confianza: {CONFIDENCE_LABEL[result.confidence] || result.confidence}</span>
            )}
            {result?.credits_used > 0 && (
              <span className="email-finder-credits">
                {result.credits_used} crédito{result.credits_used !== 1 ? 's' : ''} ZB
                {result.estimated_cost_usd > 0 && ` · $${result.estimated_cost_usd.toFixed(4)}`}
              </span>
            )}
          </div>
          {result?.catchall && (
            <div className="email-finder-catchall-note">
              <AlertIcon /> Dominio <strong>catch-all</strong>: acepta cualquier dirección, por lo que ZeroBounce no puede verificar el buzón exacto. Mostramos el patrón corporativo más probable.
            </div>
          )}
        </div>
      )}

      {!loading && !email && result && result.status === 'not_found' && (
        <div className="email-finder-not-found">
          No se encontró un correo válido en {result.tried} combinaciones probadas.
        </div>
      )}

      {!loading && result?.combinations_tried?.length > 0 && (
        <div className="email-finder-details">
          <button
            className="email-finder-details-toggle"
            onClick={() => setShowDetails(d => !d)}
          >
            {showDetails ? '▲' : '▼'} {result.combinations_tried.length} combinaciones probadas
          </button>
          {showDetails && (
            <div className="email-finder-combinations">
              {result.combinations_tried.map((c, i) => {
                const si = ZB_STATUS_LABEL[c.zb_status] || { text: c.zb_status, color: 'var(--text-muted)' }
                return (
                  <div key={i} className={`email-combo-row ${c.zb_status === 'valid' ? 'valid' : ''}`}>
                    <span className="email-combo-email">{c.email}</span>
                    <span className="email-combo-pattern">{c.pattern}</span>
                    <span className="email-combo-status" style={{ color: si.color }}>{si.text}</span>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
