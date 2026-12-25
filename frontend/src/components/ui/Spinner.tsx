export function Spinner({ label = 'Loading', className = '' }: { label?: string; className?: string }) {
  return (
    <span role="status" className={`inline-flex items-center gap-2 text-sm text-ink-400 ${className}`}>
      <span aria-hidden className="size-4 animate-spin rounded-full border-2 border-ink-600 border-t-saffron" />
      <span>{label}</span>
    </span>
  )
}
