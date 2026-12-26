import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Logo } from '../ui/Logo'
import { ThemeToggle } from '../ui/ThemeToggle'

/** Layout for the pages outside the chat (profile, orders): a leaf bar with the wordmark, then a back link. */
export function PageShell({ children, back = { to: '/', label: 'Back to Genie' } }: {
  children: ReactNode
  back?: { to: string; label: string }
}) {
  return (
    <>
      <header className="on-leaf bg-leaf">
        <div className="mx-auto flex h-14 max-w-3xl items-center justify-between px-4">
          <Link to="/" aria-label="Twiggy Genie home"><Logo /></Link>
          <ThemeToggle />
        </div>
      </header>
      <main className="animate-appear overflow-x-clip mx-auto w-full max-w-3xl px-4 pb-16 pt-5">
        <Link to={back.to} className="-ml-1 mb-5 inline-flex min-h-10 items-center gap-1.5 px-1 text-muted hover:text-fg">
          <ArrowLeft className="size-4" aria-hidden /> {back.label}
        </Link>
        {children}
      </main>
    </>
  )
}
