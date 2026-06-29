import { useState } from 'react'
import { MailIcon, LinkedInIcon, CopyIcon, CheckIcon, DownloadIcon, EyeIcon } from '../Icons'
import { Modal } from './Modal'
import { cleanCopyText, copyToClipboard, downloadText, slugify } from '../utils'

function ReportPreviewCard({ title, content, onDetail, onCopy, onDownload, copied }) {
  const preview = content.slice(0, 500) + (content.length > 500 ? '...' : '')
  return (
    <div className="outreach-report-card">
      <div className="outreach-report-title">{title}</div>
      <div className="outreach-report-preview">{preview}</div>
      <div className="outreach-actions">
        <button className="secondary-btn" onClick={onDetail}>
          <EyeIcon /> Ver detalle
        </button>
        <button className="secondary-btn" onClick={onCopy}>
          {copied ? <><CheckIcon /> ¡Copiado!</> : <><CopyIcon /> Copiar</>}
        </button>
        <button className="secondary-btn" onClick={onDownload}>
          <DownloadIcon /> Descargar .txt
        </button>
      </div>
    </div>
  )
}

export function OutreachPanel({ analysis }) {
  const coldEmail = analysis?.cold_email_report || null
  const linkedinReport = analysis?.linkedin_report || null

  const [showLinkedin, setShowLinkedin] = useState(false)
  const [modalContent, setModalContent] = useState(null)
  const [copied, setCopied] = useState({ cold: false, linkedin: false })

  const handleCopy = async (type, text) => {
    await copyToClipboard(cleanCopyText(text))
    setCopied(c => ({ ...c, [type]: true }))
    setTimeout(() => setCopied(c => ({ ...c, [type]: false })), 1500)
  }

  const handleDownload = (type, text) => {
    const safeName = slugify(analysis?.person?.fullname || 'prospecto')
    const date = new Date().toISOString().slice(0, 10).replace(/-/g, '')
    const prefix = type === 'cold' ? 'REPORTE_VENTAS' : 'REPORTE_LINKEDIN'
    downloadText(`${prefix}_${safeName}_${date}.txt`, cleanCopyText(text))
  }

  return (
    <div className="outreach-section">
      <div className="section-title">Reportes de Prospección</div>

      <div className="outreach-buttons">
        <div className="outreach-btn cold-email outreach-btn-active">
          <span className="outreach-btn-title"><MailIcon /> Cold Email</span>
          <span className="outreach-btn-subtitle">Disponible — basado en análisis completo</span>
        </div>
        <button
          className={`outreach-btn linkedin ${showLinkedin ? 'outreach-btn-active' : ''}`}
          onClick={() => setShowLinkedin(true)}
          disabled={showLinkedin}
        >
          <span className="outreach-btn-title"><LinkedInIcon /> Generar para LinkedIn</span>
          <span className="outreach-btn-subtitle">Primer mensaje optimizado</span>
        </button>
      </div>

      {coldEmail && (
        <ReportPreviewCard
          title={`Cold Email Report — ${analysis?.person?.fullname}`}
          content={coldEmail}
          onDetail={() => setModalContent({ title: `Cold Email — ${analysis?.person?.fullname}`, text: coldEmail })}
          onCopy={() => handleCopy('cold', coldEmail)}
          onDownload={() => handleDownload('cold', coldEmail)}
          copied={copied.cold}
        />
      )}

      {showLinkedin && linkedinReport && (
        <ReportPreviewCard
          title={`LinkedIn Report — ${analysis?.person?.fullname}`}
          content={linkedinReport}
          onDetail={() => setModalContent({ title: `LinkedIn — ${analysis?.person?.fullname}`, text: linkedinReport })}
          onCopy={() => handleCopy('linkedin', linkedinReport)}
          onDownload={() => handleDownload('linkedin', linkedinReport)}
          copied={copied.linkedin}
        />
      )}

      {modalContent && (
        <Modal
          title={modalContent.title}
          onClose={() => setModalContent(null)}
          footer={
            <button className="secondary-btn" onClick={() => setModalContent(null)}>Cerrar</button>
          }
        >
          {modalContent.text}
        </Modal>
      )}
    </div>
  )
}
