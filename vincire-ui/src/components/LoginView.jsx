import { useState, useRef, useEffect } from 'react'
import logoImg from '../assets/logotipo.png'
import { apiLogin } from '../api'
import { setToken } from '../auth'

export function LoginView({ onAuthenticated }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [attempts, setAttempts] = useState(0)
  const usernameRef = useRef(null)

  useEffect(() => {
    usernameRef.current?.focus()
  }, [])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    const u = username.trim()
    const p = password

    if (!u || !p) {
      setError('Por favor completa todos los campos.')
      return
    }

    setLoading(true)
    try {
      const data = await apiLogin(u, p)
      setToken(data.access_token, data.expires_at)
      onAuthenticated()
    } catch (err) {
      setAttempts(a => a + 1)
      setError(err.message || 'Credenciales incorrectas.')
      setPassword('')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-overlay">
      <div className="login-card">
        <div className="login-logo">
          <img src={logoImg} alt="CORPO OSINT" />
        </div>

        <div className="login-subtitle">Acceso restringido · Inicia sesión para continuar</div>

        <form className="login-form" onSubmit={handleSubmit} autoComplete="off" noValidate>
          <div className="login-field">
            <label className="login-label" htmlFor="login-username">Usuario</label>
            <input
              id="login-username"
              ref={usernameRef}
              type="text"
              className="login-input"
              value={username}
              onChange={e => setUsername(e.target.value)}
              autoComplete="username"
              maxLength={128}
              disabled={loading}
              spellCheck={false}
              autoCapitalize="none"
            />
          </div>

          <div className="login-field">
            <label className="login-label" htmlFor="login-password">Contraseña</label>
            <input
              id="login-password"
              type="password"
              className="login-input"
              value={password}
              onChange={e => setPassword(e.target.value)}
              autoComplete="current-password"
              maxLength={256}
              disabled={loading}
            />
          </div>

          {error && (
            <div className="login-error" role="alert" aria-live="polite">
              {error}
              {attempts >= 3 && (
                <div className="login-error-hint">
                  Recuerda: después de 5 intentos fallidos la cuenta se bloquea 30 minutos.
                </div>
              )}
            </div>
          )}

          <button
            type="submit"
            className="login-btn"
            disabled={loading || !username.trim() || !password}
          >
            {loading ? (
              <span className="login-loading"><span className="mini-spinner" /> Verificando…</span>
            ) : (
              'Iniciar sesión'
            )}
          </button>
        </form>
      </div>
    </div>
  )
}
