import { useState } from 'react'
import { EyeIcon, CopyIcon, CheckIcon } from '../Icons'
import { Modal } from './Modal'
import { cleanCopyText, cleanMarkdown, copyToClipboard } from '../utils'

const ICONS = {}

export function ReportCard({ title, icon, content, index }) {
  const [modalOpen, setModalOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const preview = content.slice(0, 300) + (content.length > 300 ? '...' : '')

  const handleCopy = async () => {
    await copyToClipboard(cleanMarkdown(content))
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  return (
    <>
      <div className="report-card">
        <div className="report-card-header">
          <div className="report-card-icon">{icon}</div>
          <div className="report-card-title">{title}</div>
        </div>
        <div className="report-card-preview">{preview}</div>
        <div className="report-card-actions">
          <button className="ghost-btn" onClick={() => setModalOpen(true)}>
            <EyeIcon /> Ver detalle
          </button>
          <button className={`ghost-btn ${copied ? 'copied' : ''}`} onClick={handleCopy}>
            {copied ? <><CheckIcon /> ¡Copiado!</> : <><CopyIcon /> Copiar</>}
          </button>
        </div>
      </div>
      {modalOpen && (
        <Modal
          title={title}
          onClose={() => setModalOpen(false)}
          footer={
            <>
              <button className="secondary-btn" onClick={async () => { await copyToClipboard(cleanCopyText(content)); setCopied(true); setTimeout(() => setCopied(false), 1500) }}>
                {copied ? <><CheckIcon /> ¡Copiado!</> : <><CopyIcon /> Copiar como texto limpio</>}
              </button>
              <button className="secondary-btn" onClick={() => setModalOpen(false)}>Cerrar</button>
            </>
          }
        >
          {content}
        </Modal>
      )}
    </>
  )
}
