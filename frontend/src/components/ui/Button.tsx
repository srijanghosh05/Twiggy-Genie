import type { ButtonHTMLAttributes } from 'react'

type Variant = 'primary' | 'ghost' | 'subtle' | 'danger'

const styles: Record<Variant, string> = {
  primary: 'accent-gradient text-ink-950 font-semibold shadow-lg shadow-coral/10 hover:brightness-110',
  ghost: 'text-ink-300 hover:bg-white/5 hover:text-ink-100',
  subtle: 'bg-ink-800 text-ink-100 border border-white/8 hover:bg-ink-700',
  danger: 'bg-rose/10 text-rose border border-rose/30 hover:bg-rose/20',
}

export function Button({ variant = 'primary', className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm transition
        disabled:cursor-not-allowed disabled:opacity-50 ${styles[variant]} ${className}`}
    />
  )
}
