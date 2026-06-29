export function slugify(text) {
  return String(text || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
}

export function formatDate(iso) {
  const d = new Date(iso)
  return d.toLocaleString('es-ES', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function cleanMarkdown(text) {
  return text
    .replace(/\*\*/g, '')
    .replace(/\*/g, '')
    .replace(/#/g, '')
    .replace(/`/g, '')
    .replace(/>/g, '')
    .replace(/~/g, '')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/\r\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

export function cleanCopyText(text) {
  let lines = text.split('\n')
  let out = []
  for (let line of lines) {
    let cleaned = line.replace(/^#{1,6}\s*/, '').replace(/\*\*/g, '').replace(/\*/g, '').replace(/`/g, '').trim()
    if (cleaned && /^[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑa-zA-ZáéíóúñÁÉÍÓÚÑ\s]+$/.test(cleaned) && cleaned.length < 80) {
      out.push(cleaned.toUpperCase())
      out.push('-'.repeat(Math.max(20, cleaned.length)))
    } else {
      out.push(cleaned)
    }
  }
  return out.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}

export function copyToClipboard(text) {
  return navigator.clipboard.writeText(text)
}

export function downloadText(filename, text) {
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export function generateId() {
  return Math.random().toString(36).slice(2) + Date.now().toString(36)
}

export function formatDuration(seconds) {
  if (seconds == null || isNaN(seconds)) return '—'
  const s = Math.max(0, Math.round(seconds))
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  const rem = s % 60
  if (m < 60) return rem ? `${m}m ${rem}s` : `${m}m`
  const h = Math.floor(m / 60)
  const remM = m % 60
  return remM ? `${h}h ${remM}m` : `${h}h`
}
