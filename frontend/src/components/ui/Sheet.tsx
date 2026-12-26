import { X } from 'lucide-react'
import { useEffect, useRef, type ReactNode } from 'react'

const FOCUSABLE = 'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled])'

/** A phone panel over the page: the menu from the left, the cart from the bottom. Focus moves in,
stays in, and goes back to the button that opened it. Escape and the backdrop close it. */
export function Sheet({ label, side, onClose, children }: {
  label: string
  side: 'left' | 'bottom'
  onClose: () => void
  children: ReactNode
}) {
  const box = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  })

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    box.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close.current()
      if (e.key !== 'Tab' || !box.current) return
      const items = [...box.current.querySelectorAll<HTMLElement>(FOCUSABLE)]
      if (!items.length) return
      const first = items[0]
      const last = items[items.length - 1]
      const at = document.activeElement
      if (e.shiftKey && (at === first || at === box.current)) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && at === last) {
        e.preventDefault()
        first.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      opener?.focus()
    }
  }, [])

  const place = side === 'left'
    ? 'inset-y-0 left-0 w-72 max-w-[85vw] animate-sheet-in on-leaf bg-leaf'
    : 'inset-x-0 bottom-0 max-h-[85dvh] animate-sheet-up overflow-y-auto rounded-t-2xl bg-page pb-[env(safe-area-inset-bottom)]'
  return (
    <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label={label}>
      <div className="absolute inset-0 bg-black/55" onClick={onClose} />
      <div ref={box} tabIndex={-1} className={`absolute outline-none ${place}`}>
        <button type="button" onClick={onClose} aria-label={`Close ${label.toLowerCase()}`}
          className="absolute right-2 top-2.5 z-10 grid size-10 place-items-center rounded-lg text-muted hover:bg-sunken hover:text-fg">
          <X size={20} aria-hidden />
        </button>
        {children}
      </div>
    </div>
  )
}
