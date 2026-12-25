import { LogOut, MessageSquare, Package } from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../../auth/AuthContext'
import type { ConversationSummary } from '../../lib/genieTypes'
import { ago } from '../../lib/format'
import { profileSummary } from '../../lib/profile'
import { paths } from '../../lib/routes'
import { Logo } from '../ui/Logo'
import { Spinner } from '../ui/Spinner'

interface Props {
  conversations: ConversationSummary[] | null
  error: string | null
  activeId?: string
  onNewChat: () => void
  onNavigate?: () => void
}

export function Sidebar({ conversations, error, activeId, onNewChat, onNavigate }: Props) {
  const { user, logout } = useAuth()
  return (
    <nav aria-label="Genie" className="flex h-full flex-col gap-4 p-3">
      <Link to="/" onClick={onNavigate} className="px-2 pt-1"><Logo /></Link>
      <button type="button" onClick={() => { onNewChat(); onNavigate?.() }}
        className="accent-gradient rounded-xl px-3 py-2.5 text-sm font-semibold text-ink-950 shadow-lg shadow-coral/10 hover:brightness-110">
        ✨ New chat
      </button>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <h2 className="px-2 pb-1 text-xs font-medium uppercase tracking-wide text-ink-400">Chats</h2>
        {conversations === null && !error && <Spinner className="px-2 py-2" label="Loading chats" />}
        {error && <p className="px-2 py-2 text-xs text-rose">{error}</p>}
        {conversations?.length === 0 && <p className="px-2 py-2 text-xs text-ink-400">No chats yet. Say hi to Genie!</p>}
        <ul className="space-y-0.5">
          {conversations?.map((c) => (
            <li key={c.id}>
              <NavLink to={paths.chat(c.id)} onClick={onNavigate}
                aria-current={c.id === activeId ? 'page' : undefined}
                className={`flex items-start gap-2 rounded-lg px-2 py-2 text-sm transition ${
                  c.id === activeId ? 'bg-white/8 text-ink-100' : 'text-ink-300 hover:bg-white/5 hover:text-ink-100'}`}>
                <MessageSquare size={14} className="mt-0.5 shrink-0 text-ink-400" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{c.title}</span>
                  <span className="block text-[11px] text-ink-400">{ago(c.updated_at)}</span>
                </span>
              </NavLink>
            </li>
          ))}
        </ul>
      </div>

      <div className="space-y-1 border-t border-white/5 pt-3">
        {user && (
          <Link to="/profile" onClick={onNavigate} aria-label="Your profile"
            className="glass block rounded-xl px-3 py-2.5 transition hover:border-saffron/30">
            <span className="block truncate text-sm font-medium">{user.name}</span>
            <span className="block truncate text-xs text-ink-400">{profileSummary(user)}</span>
          </Link>
        )}
        <NavLink to={paths.orders} onClick={onNavigate}
          className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-ink-300 hover:bg-white/5 hover:text-ink-100">
          <Package size={16} /> My orders
        </NavLink>
        <button type="button" onClick={logout}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-ink-300 hover:bg-white/5 hover:text-ink-100">
          <LogOut size={16} /> Log out
        </button>
      </div>
    </nav>
  )
}
