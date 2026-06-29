import { useEffect, useRef, useState } from 'react'
import { EllipsisIcon } from '../Icons'

export function KebabMenu({ items, size = 'md' }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    if (!open) return
    const onDoc = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  return (
    <div className={`kebab ${size}`} ref={ref}>
      <button
        className="kebab-btn"
        onClick={(e) => { e.stopPropagation(); setOpen(o => !o) }}
        aria-label="Más opciones"
      >
        <EllipsisIcon />
      </button>
      {open && (
        <div className="kebab-menu" onClick={(e) => e.stopPropagation()}>
          {items.map((item, i) => (
            <button
              key={i}
              className={`kebab-item ${item.danger ? 'danger' : ''}`}
              onClick={() => { setOpen(false); item.onClick() }}
            >
              {item.icon}<span>{item.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
