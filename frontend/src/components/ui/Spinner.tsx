export function Spinner({ label = 'Loading', className = '' }: { label?: string; className?: string }) {
  return (
    <span role="status" className={`inline-flex items-center gap-2 text-muted ${className}`}>
      <span aria-hidden className="size-4 animate-spin rounded-full border-2 border-line border-t-accent" />
      <span>{label}</span>
    </span>
  )
}
