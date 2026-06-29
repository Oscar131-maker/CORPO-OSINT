import { useEffect, useState } from 'react'
import { SettingsIcon, UserIcon, BuildingIcon, GlobeIcon, LinkedInIcon, XSocialIcon, MailIcon, SaveIcon, CheckIcon, AlertIcon } from '../Icons'
import { getSettings, saveSettings } from '../api'

const EMPTY = {
  first_name: '', last_name: '', company: '', company_size: '',
  email: '', website: '', linkedin: '', x_handle: '',
}

const COMPANY_SIZES = ['1-10', '11-50', '51-200', '201-500', '501-1000', '1000+']

export function SettingsView() {
  const [form, setForm] = useState(EMPTY)
  const [password, setPassword] = useState('')
  const [password2, setPassword2] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    getSettings()
      .then(data => { if (!cancelled) setForm({ ...EMPTY, ...Object.fromEntries(Object.entries(data).filter(([k]) => k in EMPTY).map(([k, v]) => [k, v ?? ''])) }) })
      .catch(err => { if (!cancelled) setError(`No se pudo cargar settings: ${err.message}`) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  const update = (key) => (e) => { setForm(f => ({ ...f, [key]: e.target.value })); setSaved(false) }

  const handleSave = async () => {
    setError('')
    if (password && password !== password2) {
      setError('Las contraseñas no coinciden.')
      return
    }
    setSaving(true)
    try {
      const updated = await saveSettings(form)
      setForm({ ...EMPTY, ...Object.fromEntries(Object.entries(updated).filter(([k]) => k in EMPTY).map(([k, v]) => [k, v ?? ''])) })
      setSaved(true)
      setTimeout(() => setSaved(false), 2500)
    } catch (err) {
      setError(`No se pudo guardar: ${err.message}`)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="bulk-panel">
      <div className="bulk-card">
        <div className="title-row">
          <div className="pulse-dot" />
          <h1 className="main-title">Settings</h1>
        </div>
        <div className="subtitle">Información de usuario y preferencias de cuenta</div>

        {loading ? (
          <div className="subtitle" style={{ marginTop: 24 }}>Cargando...</div>
        ) : (
          <div className="settings-form">
            <div className="settings-section-label">Perfil</div>
            <div className="settings-grid">
              <div className="form-field">
                <label className="form-label"><UserIcon /> Nombre</label>
                <input className="text-input" value={form.first_name} onChange={update('first_name')} placeholder="Tu nombre" />
              </div>
              <div className="form-field">
                <label className="form-label"><UserIcon /> Apellido</label>
                <input className="text-input" value={form.last_name} onChange={update('last_name')} placeholder="Tu apellido" />
              </div>
              <div className="form-field">
                <label className="form-label"><BuildingIcon /> Empresa</label>
                <input className="text-input" value={form.company} onChange={update('company')} placeholder="Nombre de la empresa" />
              </div>
              <div className="form-field">
                <label className="form-label"><BuildingIcon /> Tamaño de la empresa</label>
                <select className="text-input" value={form.company_size} onChange={update('company_size')}>
                  <option value="">— Seleccionar —</option>
                  {COMPANY_SIZES.map(s => <option key={s} value={s}>{s} empleados</option>)}
                </select>
              </div>
            </div>

            <div className="settings-section-label">Contacto</div>
            <div className="settings-grid">
              <div className="form-field full">
                <label className="form-label"><MailIcon /> Correo electrónico <span className="opt">(recibirás aquí los resultados de bulk)</span></label>
                <input className="text-input" type="email" value={form.email} onChange={update('email')} placeholder="tucorreo@empresa.com" />
              </div>
              <div className="form-field">
                <label className="form-label"><GlobeIcon /> Sitio web</label>
                <input className="text-input" value={form.website} onChange={update('website')} placeholder="empresa.com" />
              </div>
              <div className="form-field">
                <label className="form-label"><LinkedInIcon /> Perfil de LinkedIn</label>
                <input className="text-input" value={form.linkedin} onChange={update('linkedin')} placeholder="linkedin.com/in/tu-perfil" />
              </div>
              <div className="form-field">
                <label className="form-label"><XSocialIcon /> X</label>
                <input className="text-input" value={form.x_handle} onChange={update('x_handle')} placeholder="@tu_usuario" />
              </div>
            </div>

            <div className="settings-section-label">Seguridad <span className="opt">(próximamente)</span></div>
            <div className="settings-grid">
              <div className="form-field">
                <label className="form-label">Contraseña</label>
                <input className="text-input" type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="••••••••" autoComplete="new-password" />
              </div>
              <div className="form-field">
                <label className="form-label">Repetir contraseña</label>
                <input className="text-input" type="password" value={password2} onChange={e => setPassword2(e.target.value)} placeholder="••••••••" autoComplete="new-password" />
              </div>
            </div>

            {error && <div className="error-msg"><AlertIcon /> {error}</div>}

            <button className={`primary-btn ${saved ? 'success' : ''}`} onClick={handleSave} disabled={saving}>
              {saved ? <><CheckIcon /> Guardado</> : saving ? 'Guardando...' : <><SaveIcon /> Guardar cambios</>}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
