import { Link } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { Button } from '../components/ui/Button'
import { Logo } from '../components/ui/Logo'
import { profileSummary } from '../lib/profile'

/** Placeholder until the Genie screen (stage 3). */
export function HomePage() {
  const { user, logout } = useAuth()
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col items-center justify-center gap-6 px-4 text-center">
      <Logo className="text-xl" />
      <p className="text-ink-300">Hi {user!.name} 👋 The Genie chat arrives in the next stage.</p>
      <Link to="/profile" className="glass rounded-xl px-4 py-2 text-sm hover:bg-white/5">{profileSummary(user!)}</Link>
      <Button variant="ghost" onClick={logout}>Log out</Button>
    </main>
  )
}
