import { useState, type ReactNode } from 'react'

/** Rolls its content in when `value` changes, so an updated total or count is noticed. Still on first render. */
export function Bump({ value, children = value }: { value: string | number; children?: ReactNode }) {
  const [seen, setSeen] = useState({ value, changes: 0 })
  if (seen.value !== value) setSeen({ value, changes: seen.changes + 1 })
  return <span key={seen.changes} className={`inline-block ${seen.changes ? 'animate-roll' : ''}`}>{children}</span>
}
