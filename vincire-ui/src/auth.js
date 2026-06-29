/**
 * auth.js — In-memory token store.
 *
 * Security decisions:
 *  - Token is stored in a module-level variable (JS heap), NOT in
 *    localStorage/sessionStorage/cookie — invisible to XSS scripts
 *    that read storage APIs.
 *  - Auto-logout when the token expires (checked on every API call
 *    and on a 60-second interval).
 *  - Logout clears the token and forces a full React re-render via
 *    the registered callback.
 */

let _token = null
let _expiresAt = null   // ISO string
let _onLogout = null    // callback registered by App

export function setToken(token, expiresAt) {
  _token = token
  _expiresAt = expiresAt
}

export function getToken() {
  if (!_token) return null
  if (_expiresAt && new Date(_expiresAt) <= new Date()) {
    clearToken()
    return null
  }
  return _token
}

export function clearToken() {
  _token = null
  _expiresAt = null
  if (_onLogout) _onLogout()
}

export function isAuthenticated() {
  return getToken() !== null
}

export function registerLogoutCallback(fn) {
  _onLogout = fn
}

export function getExpiresAt() {
  return _expiresAt
}
