import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Logo } from '../ui/Logo'

/** Layout for the pages outside the chat (profile, orders): a back link and the wordmark. */
export function PageShell({ children, back = { to: '/', label: 'Back to Genie' } }: {
  children: ReactNode
  back?: { to: string; label: string }
}) {
  return (
    <main className="mx-auto w-full max-w-2xl px-4 py-8">
      <div className="mb-8 flex items-center justify-between">
        <Link to={back.to} className="inline-flex items-center gap-2 text-sm text-ink-300 hover:text-ink-100">
          <ArrowLeft className="size-4" aria-hidden /> {back.label}
        </Link>
        <Link to="/" aria-label="Twiggy Genie home"><Logo /></Link>
      </div>
      {children}
    </main>
  )
}
