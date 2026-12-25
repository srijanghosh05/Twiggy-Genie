import { Link } from 'react-router-dom'
import { Logo } from '../components/ui/Logo'

/** Placeholder until the orders list and detail views (stage 4). */
export function OrdersPage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col items-center justify-center gap-4 px-4 text-center">
      <Logo className="text-xl" />
      <p className="text-ink-300">📦 Your order history is coming soon. Live tracking already works in the chat.</p>
      <Link to="/" className="rounded-xl border border-white/10 px-4 py-2 text-sm hover:bg-white/5">← Back to Genie</Link>
    </main>
  )
}
