import type { CSSProperties } from 'react'

const COLORS = ['var(--color-turmeric)', 'var(--ok)', 'var(--danger)', 'var(--accent)']
/** Fixed directions, so rendering stays pure: a fan of 20 pieces, up and out. */
const PIECES = Array.from({ length: 20 }, (_, i) => {
  const angle = Math.PI * (0.08 + (0.84 * i) / 19)
  const reach = 90 + ((i * 47) % 80)
  return { x: Math.round(-Math.cos(angle) * reach * 1.3), y: Math.round(-Math.sin(angle) * reach), r: ((i * 137) % 720) - 360, d: (i * 29) % 120 }
})

/** One burst, from the last stop of the progress bar. Place it in a `relative` box. */
export function Confetti() {
  return (
    <span aria-hidden data-testid="confetti" className="pointer-events-none absolute left-[90%] top-4 z-10">
      {PIECES.map((p, i) => (
        <span key={i} className="absolute h-2.5 w-1.5 animate-confetti rounded-[1px]"
          style={{ background: COLORS[i % 4], animationDelay: `${p.d}ms`, '--x': `${p.x}px`, '--y': `${p.y}px`, '--r': `${p.r}deg` } as CSSProperties} />
      ))}
    </span>
  )
}
