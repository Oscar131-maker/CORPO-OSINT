import { useState, useRef, useEffect } from 'react'
import { SearchIcon, XCircleIcon } from '../Icons'

/**
 * SearchableSelect — dropdown selector with integrated search filter.
 * Props:
 *   options: string[]
 *   value: string
 *   onChange: (val: string) => void
 *   placeholder: string
 *   emptyLabel: string  — label shown when value is ''
 */
export function SearchableSelect({ options, value, onChange, placeholder = 'Buscar...', emptyLabel = 'Todos' }) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const ref = useRef(null)
  const inputRef = useRef(null)

  const filtered = query
    ? options.filter(o => o.toLowerCase().includes(query.toLowerCase()))
    : options

  useEffect(() => {
    if (!open) { setQuery('') ; return }
    setTimeout(() => inputRef.current?.focus(), 0)
  }, [open])

  useEffect(() => {
    const onClickOutside = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', onClickOutside)
    return () => document.removeEventListener('mousedown', onClickOutside)
  }, [])

  const select = (val) => { onChange(val); setOpen(false) }

  return (
    <div className={`ss-root ${open ? 'open' : ''}`} ref={ref}>
      <button
        type="button"
        className={`ss-trigger ${value ? 'has-value' : ''}`}
        onClick={() => setOpen(o => !o)}
      >
        <span className="ss-trigger-label">{value || emptyLabel}</span>
        {value
          ? <span className="ss-clear" onClick={e => { e.stopPropagation(); onChange('') }}><XCircleIcon /></span>
          : <span className="ss-arrow">▾</span>
        }
      </button>

      {open && (
        <div className="ss-dropdown">
          <div className="ss-search">
            <SearchIcon />
            <input
              ref={inputRef}
              className="ss-search-input"
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder={placeholder}
            />
          </div>
          <div className="ss-list">
            <div
              className={`ss-option ${!value ? 'active' : ''}`}
              onClick={() => select('')}
            >
              {emptyLabel}
            </div>
            {filtered.length === 0
              ? <div className="ss-no-results">Sin resultados</div>
              : filtered.map(opt => (
                <div
                  key={opt}
                  className={`ss-option ${value === opt ? 'active' : ''}`}
                  onClick={() => select(opt)}
                >
                  {opt}
                </div>
              ))
            }
          </div>
        </div>
      )}
    </div>
  )
}
