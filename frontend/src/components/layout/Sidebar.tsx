import { LogOut, Package } from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../../auth/AuthContext'
import type { ConversationSummary } from '../../lib/genieTypes'
import { ago } from '../../lib/format'
import { profileSummary } from '../../lib/profile'
import { paths } from '../../lib/routes'
import { Button } from '../ui/Button'
import { Logo } from '../ui/Logo'
import { Spinner } from '../ui/Spinner'
import { ThemeToggle } from '../ui/ThemeToggle'

interface Props {
  conversations: ConversationSummary[] | null
  error: string | null
  activeId?: string
  onNewChat: () => void
  onNavigate?: () => void
}

const row = 'flex min-h-10 items-center gap-2.5 rounded-lg px-3 text-muted transition-colors hover:bg-sunken hover:text-fg'

export function Sidebar({ conversations, error, activeId, onNewChat, onNavigate }: Props) {
  const { user, logout } = useAuth()
  return (
    <nav aria-label="Genie" className="flex h-full flex-col gap-4 p-3">
      <Link to="/" onClick={onNavigate} className="self-start px-2 pt-2"><Logo /></Link>
      <Button onClick={() => { onNewChat(); onNavigate?.() }}>✨ New chat</Button>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <h2 className="px-3 pb-1 text-sm text-muted">Your chats</h2>
        {conversations === null && !error && <Spinner className="px-3 py-2" label="Loading chats" />}
        {error && <p className="px-3 py-2 text-sm text-danger">{error}</p>}
        {conversations?.length === 0 && <p className="px-3 py-1 text-muted">Chats you start will show up here.</p>}
        <ul className="space-y-0.5">
          {conversations?.map((c) => (
            <li key={c.id}>
              <NavLink to={paths.chat(c.id)} onClick={onNavigate}
                aria-current={c.id === activeId ? 'page' : undefined}
                className={`block rounded-lg px-3 py-1.5 leading-snug transition-colors ${
                  c.id === activeId ? 'bg-surface text-fg' : 'hover:bg-sunken'}`}>
                <span className="block truncate">{c.title}</span>
                <span className="block text-sm text-muted">{ago(c.updated_at)}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      </div>

      <div className="space-y-0.5 border-t border-line pt-3">
        {user && (
          <Link to="/profile" onClick={onNavigate} aria-label="Your profile" title="Edit your profile"
            className="mb-1 block rounded-lg px-3 py-2 leading-snug transition-colors hover:bg-sunken">
            <span className="block truncate font-semibold">{user.name}</span>
            <span className="block text-sm text-muted">{profileSummary(user)}</span>
          </Link>
        )}
        <NavLink to={paths.orders} onClick={onNavigate} className={row}>
          <Package size={18} aria-hidden /> My orders
        </NavLink>
        <div className="flex items-center gap-1">
          <button type="button" onClick={logout} className={`${row} flex-1`}>
            <LogOut size={18} aria-hidden /> Log out
          </button>
          <ThemeToggle />
        </div>
      </div>
    </nav>
  )
}
