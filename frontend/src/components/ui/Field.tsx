import { useId, type ReactNode } from 'react'

/** A labelled form field with its error shown right under it (and linked for screen readers). */
export function Field({ label, error, hint, children }: {
  label: string
  error?: string
  hint?: string
  children: (props: { id: string; 'aria-invalid': boolean; 'aria-describedby'?: string }) => ReactNode
}) {
  const id = useId()
  const describedBy = error ? `${id}-error` : hint ? `${id}-hint` : undefined
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-ink-300">{label}</label>
      {children({ id, 'aria-invalid': Boolean(error), 'aria-describedby': describedBy })}
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-xs text-rose">{error}</p>
      ) : hint ? (
        <p id={`${id}-hint`} className="text-xs text-ink-400">{hint}</p>
      ) : null}
    </div>
  )
}

export const inputClass =
  'w-full rounded-xl border border-white/10 bg-ink-900/80 px-3.5 py-2.5 text-sm text-ink-100 ' +
  'placeholder:text-ink-400 transition focus:border-saffron/60 focus:outline-none ' +
  'aria-[invalid=true]:border-rose/60'
