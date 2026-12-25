export function Logo({ className = '' }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 font-semibold tracking-tight ${className}`}>
      <span aria-hidden className="accent-gradient grid size-8 place-items-center rounded-xl text-lg shadow-lg shadow-coral/20">🧞</span>
      <span>Twiggy <span className="accent-text">Genie</span></span>
    </span>
  )
}
