import { getToken, clearToken } from './auth'

const API_BASE = '/api'

async function request(method, path, body) {
  const opts = { method, headers: {} }
  const token = getToken()
  if (token) opts.headers['Authorization'] = `Bearer ${token}`
  if (body) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  }
  const res = await fetch(`${API_BASE}${path}`, opts)
  if (res.status === 401) {
    clearToken()
    throw new Error('Sesión expirada. Por favor inicia sesión nuevamente.')
  }
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(text || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Auth ───
export async function apiLogin(username, password) {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (res.status === 429) {
    const data = await res.json().catch(() => ({}))
    throw new Error(data.detail || 'Demasiados intentos. Intenta más tarde.')
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new Error(data.detail || 'Credenciales incorrectas.')
  }
  return res.json()
}

// ─── Pipeline ───
export async function startPipeline(input) {
  return request('POST', '/pipeline/run', input)
}

export async function getPipelineStatus(runId) {
  return request('GET', `/pipeline/${runId}/status`)
}

export async function getPipelineReport(runId) {
  return request('GET', `/pipeline/${runId}/report`)
}

export async function generateColdEmail(runId) {
  return request('POST', `/pipeline/${runId}/generate/cold-email`)
}

export async function generateLinkedIn(runId) {
  return request('POST', `/pipeline/${runId}/generate/linkedin`)
}

export async function checkPipelineCache(linkedinUrl) {
  return request('GET', `/pipeline/check-cache?linkedin_url=${encodeURIComponent(linkedinUrl)}`)
}

// ─── Analyses CRUD ───
export async function listAnalyses(q) {
  const qs = q ? `?q=${encodeURIComponent(q)}` : ''
  return request('GET', `/analyses${qs}`)
}

export async function createAnalysis(analysis) {
  return request('POST', '/analyses', analysis)
}

export async function getAnalysis(id) {
  return request('GET', `/analyses/${id}`)
}

export async function deleteAnalysis(id) {
  return request('DELETE', `/analyses/${id}`)
}

// ─── Bulk ───
export async function bulkDetect(file) {
  const form = new FormData()
  form.append('file', file)
  const token = getToken()
  // NOTE: do NOT set Content-Type here — the browser must set the multipart
  // boundary automatically. We only attach the auth token.
  const res = await fetch(`${API_BASE}/bulk/detect`, {
    method: 'POST',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: form,
  })
  if (res.status === 401) {
    clearToken()
    throw new Error('Sesión expirada. Por favor inicia sesión nuevamente.')
  }
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(text || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function bulkStart(payload) {
  return request('POST', '/bulk/start', payload)
}

export async function bulkListJobs() {
  return request('GET', '/bulk/jobs')
}

export async function bulkJobDetail(jobId) {
  return request('GET', `/bulk/jobs/${jobId}`)
}

export async function getApifyRaw(analysisId) {
  return request('GET', `/analyses/${analysisId}/apify-raw`)
}

export async function getPipelineApifyRaw(runId) {
  return request('GET', `/pipeline/${runId}/apify-raw`)
}

export async function bulkLiveLogs(jobId) {
  return request('GET', `/bulk/jobs/${jobId}/logs`)
}

export async function bulkRenameJob(jobId, name) {
  return request('PATCH', `/bulk/jobs/${jobId}`, { name })
}

export async function bulkDeleteJob(jobId) {
  const token = getToken()
  const res = await fetch(`${API_BASE}/bulk/jobs/${jobId}`, {
    method: 'DELETE',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (res.status === 401) {
    clearToken()
    throw new Error('Sesión expirada. Por favor inicia sesión nuevamente.')
  }
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}

// ─── Email finder ───
export async function findEmail(analysisId) {
  return request('POST', `/analyses/${analysisId}/find-email`)
}

export async function getZeroBounceCredits() {
  return request('GET', '/zerobounce/credits')
}

// ─── Settings ───
export async function getSettings() {
  return request('GET', '/settings')
}

export async function saveSettings(payload) {
  return request('PUT', '/settings', payload)
}

export async function bulkDownload(jobId, format) {
  const token = getToken()
  const res = await fetch(`${API_BASE}/bulk/jobs/${jobId}/download?format=${format}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(text || `HTTP ${res.status}`)
  }
  const blob = await res.blob()
  const disposition = res.headers.get('Content-Disposition') || ''
  const match = disposition.match(/filename="?([^"]+)"?/)
  const filename = match ? match[1] : `corpo_osint_result.${format}`
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
