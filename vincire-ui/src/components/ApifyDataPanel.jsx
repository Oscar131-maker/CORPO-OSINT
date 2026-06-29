import { useState, useCallback } from 'react'
import { getApifyRaw } from '../api'
import { copyToClipboard, downloadText, slugify } from '../utils'
import { CopyIcon, CheckIcon, DownloadIcon, EyeIcon, CloseIcon } from '../Icons'

// ─── Data filters ───────────────────────────────────────────────────────────

function filterProfile(items) {
  if (!items?.length) return []
  return items  // full output as requested
}

function filterPost(post) {
  const stats = post.stats || {}
  const author = post.author || {}
  return {
    text: post.text || '',
    url: post.url || '',
    autor: [author.first_name, author.last_name].filter(Boolean).join(' ') || author.name || '',
    stats: {
      total_reacciones: stats.total_reactions ?? 0,
      me_gusta: stats.like ?? 0,
      celebrar: stats.celebrate ?? 0,
      apoyar: stats.support ?? 0,
      me_encanta: stats.love ?? 0,
      interesante: stats.insight ?? 0,
      gracioso: stats.funny ?? 0,
      comentarios: stats.comments ?? 0,
      reposts: stats.reposts ?? 0,
    },
  }
}

function filterComment(c) {
  const cs = c.comment_stats || {}
  const cr = cs.reactions || {}
  const post = c.post || {}
  const pa = post.post_author || {}
  const ps = post.post_stats || {}
  const psr = ps.reactions || {}
  return {
    avatar: c.profile_picture || '',
    nombre: c.name || '',
    headline: c.subtitle || '',
    comentario: c.comment_text || '',
    stats_comentario: {
      me_gusta: cr.like ?? 0,
      comentarios: cs.comments ?? 0,
    },
    fecha: c.created_at?.formatted || '',
    post: {
      texto: post.post_text || '',
      autor_nombre: pa.name || '',
      autor_headline: pa.headline || '',
      me_gusta: psr.like ?? 0,
      comentarios: ps.comments ?? 0,
      reposts: ps.reposts ?? 0,
      fecha: post.created_at?.formatted || '',
      url: post.post_url || '',
    },
  }
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

function toJson(data) {
  return JSON.stringify(data, null, 2)
}

// ─── JSON Modal ───────────────────────────────────────────────────────────────

function JsonModal({ title, data, filename, onClose }) {
  const [copied, setCopied] = useState(false)
  const json = toJson(data)

  const handleCopy = async () => {
    await copyToClipboard(json)
    setCopied(true)
    setTimeout(() => setCopied(false), 1600)
  }

  const handleDownload = () => downloadText(`${filename}.json`, json)

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal apify-modal" onClick={e => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title">{title}</div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <button className="secondary-btn" onClick={handleCopy}>
              {copied ? <><CheckIcon /> ¡Copiado!</> : <><CopyIcon /> Copiar JSON</>}
            </button>
            <button className="secondary-btn" onClick={handleDownload}>
              <DownloadIcon /> Descargar .json
            </button>
            <button className="icon-btn" onClick={onClose}><CloseIcon /></button>
          </div>
        </div>
        <div className="modal-body apify-modal-body">
          <pre className="apify-json-pre">{json}</pre>
        </div>
      </div>
    </div>
  )
}

// ─── Data Card ────────────────────────────────────────────────────────────────

function ApifyCard({ title, subtitle, count, icon, onDetail, onCopy, onDownload, copied, available }) {
  return (
    <div className={`apify-card ${!available ? 'apify-card-unavailable' : ''}`}>
      <div className="apify-card-header">
        <div className="apify-card-icon">{icon}</div>
        <div>
          <div className="apify-card-title">{title}</div>
          <div className="apify-card-subtitle">{available ? subtitle : 'Sin datos'}</div>
        </div>
      </div>
      {available && (
        <div className="apify-card-count">{count}</div>
      )}
      <div className="apify-card-actions">
        <button className="secondary-btn" onClick={onDetail} disabled={!available}>
          <EyeIcon /> Ver Detalles
        </button>
        <button className="secondary-btn icon-only" onClick={onCopy} disabled={!available} title="Copiar JSON">
          {copied ? <CheckIcon /> : <CopyIcon />}
        </button>
        <button className="secondary-btn icon-only" onClick={onDownload} disabled={!available} title="Descargar JSON">
          <DownloadIcon />
        </button>
      </div>
    </div>
  )
}

// ─── Main component ───────────────────────────────────────────────────────────

export function ApifyDataPanel({ analysis }) {
  const [raw, setRaw] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [modal, setModal] = useState(null)   // { title, data, filename }
  const [copied, setCopied] = useState({ profile: false, posts: false, comments: false })

  const hasRaw = analysis?.has_apify_raw

  const ensureLoaded = useCallback(async () => {
    if (raw) return raw
    setLoading(true)
    setError('')
    try {
      const data = await getApifyRaw(analysis.id)
      setRaw(data)
      return data
    } catch (e) {
      setError('No se pudieron cargar los datos raw de Apify.')
      return null
    } finally {
      setLoading(false)
    }
  }, [raw, analysis.id])

  const slug = slugify(analysis?.person?.fullname || 'perfil')

  const handleDetail = async (type) => {
    const data = await ensureLoaded()
    if (!data) return
    const map = {
      profile: { title: 'LinkedIn Profile — JSON completo', data: filterProfile(data.profile), filename: `${slug}_profile` },
      posts:   { title: 'Posts — Datos filtrados', data: (data.posts || []).map(filterPost), filename: `${slug}_posts` },
      comments:{ title: 'Comentarios — Datos filtrados', data: (data.comments || []).map(filterComment), filename: `${slug}_comments` },
    }
    setModal(map[type])
  }

  const handleCopy = async (type) => {
    const data = await ensureLoaded()
    if (!data) return
    const map = {
      profile: filterProfile(data.profile),
      posts:   (data.posts || []).map(filterPost),
      comments:(data.comments || []).map(filterComment),
    }
    await copyToClipboard(toJson(map[type]))
    setCopied(c => ({ ...c, [type]: true }))
    setTimeout(() => setCopied(c => ({ ...c, [type]: false })), 1600)
  }

  const handleDownload = async (type) => {
    const data = await ensureLoaded()
    if (!data) return
    const map = {
      profile: { data: filterProfile(data.profile), name: `${slug}_profile` },
      posts:   { data: (data.posts || []).map(filterPost), name: `${slug}_posts` },
      comments:{ data: (data.comments || []).map(filterComment), name: `${slug}_comments` },
    }
    const { data: d, name } = map[type]
    downloadText(`${name}.json`, toJson(d))
  }

  const profileCount = raw?.profile?.length ?? analysis?.metadata?.posts_count != null ? null : null
  const postsCount   = raw?.posts?.length   ?? null
  const commentsCount= raw?.comments?.length ?? null

  const counts = {
    profile: raw ? `${raw.profile?.length ?? 0} item(s)` : (hasRaw ? '—' : 'No disponible'),
    posts:   raw ? `${raw.posts?.length ?? 0} posts` : (hasRaw ? '—' : 'No disponible'),
    comments:raw ? `${raw.comments?.length ?? 0} comentarios` : (hasRaw ? '—' : 'No disponible'),
  }

  return (
    <div className="apify-section">
      <div className="section-title">Datos del perfil de LinkedIn</div>

      {error && <div className="error-msg" style={{ marginBottom: 12 }}>{error}</div>}

      <div className="apify-cards-grid">
        <ApifyCard
          title="LinkedIn Profile"
          subtitle="Datos completos del actor de perfil"
          count={counts.profile}
          icon={
            <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
              <path d="M20.5 2h-17A1.5 1.5 0 002 3.5v17A1.5 1.5 0 003.5 22h17a1.5 1.5 0 001.5-1.5v-17A1.5 1.5 0 0020.5 2zM8 19H5v-9h3zM6.5 8.25A1.75 1.75 0 118.3 6.5a1.78 1.78 0 01-1.8 1.75zM19 19h-3v-4.74c0-1.42-.6-1.93-1.38-1.93A1.74 1.74 0 0013 14.19V19h-3v-9h2.9v1.3a3.11 3.11 0 012.7-1.4c1.55 0 3.36.86 3.36 3.66z" />
            </svg>
          }
          available={hasRaw}
          onDetail={() => handleDetail('profile')}
          onCopy={() => handleCopy('profile')}
          onDownload={() => handleDownload('profile')}
          copied={copied.profile}
        />

        <ApifyCard
          title="Posts"
          subtitle="Texto, URL, autor y estadísticas"
          count={counts.posts}
          icon={
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/><polyline points="10 9 9 9 8 9"/>
            </svg>
          }
          available={hasRaw}
          onDetail={() => handleDetail('posts')}
          onCopy={() => handleCopy('posts')}
          onDownload={() => handleDownload('posts')}
          copied={copied.posts}
        />

        <ApifyCard
          title="Comentarios"
          subtitle="Avatar, texto, estadísticas y contexto del post"
          count={counts.comments}
          icon={
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/>
            </svg>
          }
          available={hasRaw}
          onDetail={() => handleDetail('comments')}
          onCopy={() => handleCopy('comments')}
          onDownload={() => handleDownload('comments')}
          copied={copied.comments}
        />
      </div>

      {loading && <div className="apify-loading">Cargando datos Apify...</div>}

      {modal && (
        <JsonModal
          title={modal.title}
          data={modal.data}
          filename={modal.filename}
          onClose={() => setModal(null)}
        />
      )}
    </div>
  )
}
