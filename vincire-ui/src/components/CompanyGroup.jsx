import { useState } from 'react'
import { ChevronDownIcon, BuildingIcon } from '../Icons'
import { CompanyModal } from './CompanyModal'
import { formatDate } from '../utils'

export function CompanyGroup({ domain, contacts, activeId, onSelect }) {
  const [open, setOpen] = useState(true)
  const [showModal, setShowModal] = useState(false)
  const tech = contacts[0]?.metadata?.tech_stack?.slice(0, 2).join(' · ') || null

  return (
    <div className="company-group">
      <div className="company-header" onClick={() => setOpen(o => !o)}>
        <div className="company-meta">
          <div className="company-domain"><BuildingIcon /> {domain}</div>
          <div className="company-count">{contacts.length} contacto{contacts.length !== 1 ? 's' : ''}</div>
          {tech && <div className="tech-chip">{tech}</div>}
        </div>
        <div className="company-actions">
          <button className="icon-btn" onClick={e => { e.stopPropagation(); setShowModal(true) }} title="Ver empresa">
            <BuildingIcon />
          </button>
          <div className={`chevron ${open ? 'open' : ''}`}><ChevronDownIcon /></div>
        </div>
      </div>
      {open && (
        <div className="company-contacts">
          {contacts.map(a => (
            <div
              key={a.id}
              className={`history-item ${a.id === activeId ? 'active' : ''}`}
              onClick={() => onSelect(a.id)}
            >
              <div className="history-name">{a.person.fullname}</div>
              <div className="history-company">{a.person.title}</div>
              <div className="history-date">{formatDate(a.timestamp)}</div>
            </div>
          ))}
        </div>
      )}
      {showModal && (
        <CompanyModal
          company={{
            domain,
            tech_stack: contacts[0]?.metadata?.tech_stack || [],
            sitemap_count: contacts[0]?.metadata?.sitemap_count || 0,
            company_profile: contacts[0]?.sections?.company_profile || '',
          }}
          contacts={contacts}
          onClose={() => setShowModal(false)}
        />
      )}
    </div>
  )
}
