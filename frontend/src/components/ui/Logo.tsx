/** The mark: a curry serving boat that is also a genie's lamp, steam and all. */
export function Mark({ className = 'size-7', steaming = false }: { className?: string; steaming?: boolean }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <path fill="currentColor" d="M1.500 12c4.500 0 6 3 9.500 3h14c0 6-3.800 9.500-9 9.500-5.500 0-9-3-10.200-7.300C5.100 14.800 3.800 13 1.500 12ZM11.500 28.500l1.700-3h5.600l1.700 3z" />
      <g fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <path d="M25 16.500c5-1.500 5.500 4.500-1.500 5.200" />
        <path d="M17 11.500c-3.500-3 3.500-5 0-9" pathLength={1} className={steaming ? 'animate-wisp [stroke-dasharray:1]' : undefined} />
      </g>
    </svg>
  )
}

export function Logo({ className = '', steaming = false }: { className?: string; steaming?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-2 text-xl font-bold leading-none font-stretch-semi-condensed ${className}`}>
      <Mark steaming={steaming} className="size-7 text-accent" />
      <span className="translate-y-px">Twiggy Genie</span>
    </span>
  )
}
