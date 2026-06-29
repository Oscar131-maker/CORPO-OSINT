import { useState } from 'react'
import { Modal } from './Modal'
import { BuildingIcon, CopyIcon, CheckIcon } from '../Icons'
import { cleanCopyText, copyToClipboard } from '../utils'

export function CompanyModal({ company, contacts, onClose }) {
  const [copied, setCopied] = useState(false)
  const tech = company.tech_stack?.slice(0, 3).join(' · ') || 'Sin datos'

  const exportText = () => {
    const lines = [
      `DOMINIO: ${company.domain}`,
      `TECH STACK: ${company.tech_stack?.join(', ') || 'N/A'}`,
      `SITEMAP: ${company.sitemap_count || 0} URLs`,
      `CONTACTOS ANALIZADOS: ${contacts.length}`,
      '',
      'CONTACTOS:',
      ...contacts.map(c => `- ${c.person.fullname} (${c.person.title}) · ${c.linkedinUrl}`),
      '',
      'RESUMEN EMPRESA:',
      company.company_profile || 'No disponible',
    ]
    return lines.join('\n')
  }

  return (
    <Modal
      title={<>Dominio: {company.domain}</>}
      onClose={onClose}
      footer={
        <button className="secondary-btn" onClick={async () => { await copyToClipboard(cleanCopyText(exportText())); setCopied(true); setTimeout(() => setCopied(false), 1500) }}>
          {copied ? <><CheckIcon /> ¡Copiado!</> : <><CopyIcon /> Copiar todo</>}
        </button>
      }
    >
      <div className="company-modal-grid">
        <div className="company-modal-block">
          <h4><BuildingIcon /> Tech Stack</h4>
          <ul>{company.tech_stack?.length ? company.tech_stack.map(t => <li key={t}>{t}</li>) : <li>Sin datos</li>}</ul>
        </div>
        <div className="company-modal-block">
          <h4>Sitemap</h4>
          <p>{company.sitemap_count || 0} URLs detectadas</p>
        </div>
        <div className="company-modal-block" style={{ gridColumn: '1 / -1' }}>
          <h4>Resumen de perfil</h4>
          <p>{company.company_profile || 'Resumen no disponible.'}</p>
        </div>
        <div className="company-modal-block" style={{ gridColumn: '1 / -1' }}>
          <h4>Contactos analizados ({contacts.length})</h4>
          <ul>{contacts.map(c => <li key={c.id}>{c.person.fullname} — {c.person.title}</li>)}</ul>
        </div>
      </div>
    </Modal>
  )
}
