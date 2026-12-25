import { Menu, ShoppingCart, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useMatch, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { CartPanel } from '../components/cart/CartPanel'
import { Composer, type ComposerHandle } from '../components/chat/Composer'
import { EmptyChat } from '../components/chat/EmptyChat'
import { MessageView } from '../components/chat/MessageView'
import { Sidebar } from '../components/layout/Sidebar'
import { Logo } from '../components/ui/Logo'
import { Spinner } from '../components/ui/Spinner'
import { useCart } from '../hooks/useCart'
import { useSpeaker } from '../hooks/useSpeech'
import { ApiError } from '../lib/api'
import {
  activePreview, applyEvent, assistantMessage, endInterrupted, fromHistory, plainText, userMessage,
  type AssistantMessage, type ChatMessage,
} from '../lib/chat'
import { genieApi } from '../lib/genieApi'
import { paths, patterns } from '../lib/routes'
import type { ConversationSummary } from '../lib/genieTypes'

export function GeniePage() {
  const conversationId = useMatch(patterns.chat)?.params.conversationId
  const navigate = useNavigate()
  const { user } = useAuth()
  const speaker = useSpeaker()
  const cart = useCart()
  const composer = useRef<ComposerHandle>(null)

  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [streaming, setStreaming] = useState(false)
  const [cartEdited, setCartEdited] = useState(false) // edited in the panel since the latest preview
  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null)
  const [convError, setConvError] = useState<string | null>(null)
  const [menuOpen, setMenuOpen] = useState(false)
  const [cartOpen, setCartOpen] = useState(false)
  const [hour] = useState(() => new Date().getHours())

  const abortRef = useRef<AbortController | null>(null)
  const streamingRef = useRef(false)
  /** Set when we navigate to a conversation we just created, so it isn't reloaded mid-stream. */
  const ownNavRef = useRef<string | null>(null)

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await genieApi.listConversations())
      setConvError(null)
    } catch (e) {
      setConvError(e instanceof ApiError ? e.message : 'Could not load your chats')
    }
  }, [])

  useEffect(() => {
    refreshConversations()
  }, [refreshConversations])

  // Load the conversation in the URL.
  useEffect(() => {
    if (conversationId && ownNavRef.current === conversationId) {
      ownNavRef.current = null
      return
    }
    abortRef.current?.abort() // leaving a chat stops its running turn
    setCartEdited(false)
    setLoadError(null)
    if (!conversationId) {
      setMessages([])
      setLoading(false)
      return
    }
    let alive = true
    setLoading(true)
    setMessages([])
    genieApi.getConversation(conversationId)
      .then((c) => alive && setMessages(fromHistory(c.messages)))
      .catch((e) => alive && setLoadError(
        e instanceof ApiError && e.status === 404 ? "This chat doesn't exist or isn't yours." : e instanceof ApiError ? e.message : 'Could not load this chat'))
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [conversationId])

  // Stop any running turn when the screen closes.
  useEffect(() => () => abortRef.current?.abort(), [])

  const send = useCallback(async (text: string) => {
    if (streamingRef.current) return
    streamingRef.current = true
    setStreaming(true)
    speaker.silence()

    let local: AssistantMessage = assistantMessage()
    const key = local.key
    const commit = () => {
      const snapshot = local
      setMessages((ms) => ms.map((m) => (m.key === key ? snapshot : m)))
    }
    setMessages((ms) => [...ms, userMessage(text), local])

    const ctrl = new AbortController()
    abortRef.current = ctrl
    let finished = false
    try {
      let id = conversationId
      if (!id) {
        id = (await genieApi.createConversation()).id
        if (ctrl.signal.aborted) throw new DOMException('Aborted', 'AbortError')
        ownNavRef.current = id
        navigate(paths.chat(id))
      }
      for await (const ev of genieApi.sendMessage(id, text, ctrl.signal)) {
        if (ev.event === 'cart') {
          cart.setCart(ev.data.cart)
          continue
        }
        if (ev.event === 'preview') setCartEdited(false)
        if (ev.event === 'done') finished = true
        local = applyEvent(local, ev)
        commit()
      }
      if (!finished) {
        local = endInterrupted(local, 'NETWORK', 'The reply was cut off. Please try again.')
        commit()
      }
    } catch (e) {
      local = ctrl.signal.aborted
        ? endInterrupted(local, 'STOPPED', 'Stopped')
        : endInterrupted(local, 'NETWORK', e instanceof ApiError ? e.message : 'Something went wrong. Please try again.')
      commit()
    } finally {
      if (abortRef.current === ctrl) abortRef.current = null
      streamingRef.current = false
      setStreaming(false)
      refreshConversations()
      if (!finished) cart.refresh() // Genie may have changed the cart before it stopped
    }
    if (finished) speaker.speak(plainText(local))
  }, [conversationId, navigate, cart, speaker, refreshConversations])

  const stop = useCallback(() => abortRef.current?.abort(), [])

  const newChat = useCallback(() => {
    composer.current?.focus()
    navigate('/')
  }, [navigate])

  const active = activePreview(messages)
  const onQty = async (dishId: string, qty: number) => {
    const ok = qty <= 0 ? await cart.remove(dishId) : await cart.setQty(dishId, qty)
    if (ok && active) setCartEdited(true)
  }
  const onRemove = async (dishId: string) => {
    if ((await cart.remove(dishId)) && active) setCartEdited(true)
  }

  // Keep the newest message in view, unless the user scrolled up to read.
  const scroller = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  useEffect(() => {
    const el = scroller.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [messages])

  // Escape closes the mobile menu and cart sheet.
  useEffect(() => {
    if (!menuOpen && !cartOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMenuOpen(false)
        setCartOpen(false)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [menuOpen, cartOpen])

  if (!user) return null
  const cartCount = cart.cart?.items.reduce((s, i) => s + i.qty, 0) ?? 0
  const lastIdx = messages.length - 1
  const retryText = (i: number) => {
    for (let j = i - 1; j >= 0; j--) {
      const m = messages[j]
      if (m.role === 'user') return m.text
    }
    return null
  }

  const panel = (
    <CartPanel cart={cart.cart} error={cart.error} budget={user.default_budget} busy={cart.busy}
      locked={streaming} changedNote={cartEdited && active !== null} onQty={onQty} onRemove={onRemove} />
  )
  const sidebar = (onNavigate?: () => void) => (
    <Sidebar conversations={conversations} error={convError} activeId={conversationId}
      onNewChat={newChat} onNavigate={onNavigate} />
  )

  return (
    <div className="grid h-dvh lg:grid-cols-[256px_minmax(0,1fr)_320px]">
      <aside className="hidden border-r border-white/5 bg-ink-900/60 lg:block">{sidebar()}</aside>

      <main className="flex min-h-0 min-w-0 flex-col">
        <header className="flex items-center justify-between border-b border-white/5 px-3 py-2 lg:hidden">
          <button type="button" onClick={() => setMenuOpen(true)} aria-label="Open menu"
            className="grid size-10 place-items-center rounded-xl text-ink-300 hover:bg-white/5"><Menu size={20} /></button>
          <Link to="/"><Logo /></Link>
          <span className="size-10" />
        </header>

        <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto"
          onScroll={(e) => {
            const el = e.currentTarget
            stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120
          }}>
          {loading && <div className="grid h-full place-items-center"><Spinner label="Loading chat" /></div>}
          {loadError && (
            <div className="grid h-full place-items-center px-4 text-center">
              <div className="space-y-3">
                <p className="text-rose">{loadError}</p>
                <button type="button" onClick={newChat} className="rounded-xl border border-white/10 px-3 py-2 text-sm hover:bg-white/5">
                  ✨ Start a new chat
                </button>
              </div>
            </div>
          )}
          {!loading && !loadError && messages.length === 0 && <EmptyChat user={user} onPick={send} hour={hour} />}
          {!loading && !loadError && messages.length > 0 && (
            <div className="mx-auto max-w-3xl space-y-6 px-4 py-6" aria-live="polite">
              {messages.map((m, i) => (
                <MessageView key={m.key} message={m} activePreviewKey={active?.key ?? null}
                  previewStale={cartEdited} busy={streaming}
                  onConfirm={() => send('yes')} onChange={() => composer.current?.focus()}
                  onRetry={i === lastIdx && !streaming && retryText(i) ? () => send(retryText(i)!) : undefined} />
              ))}
            </div>
          )}
        </div>

        <div className="mx-auto w-full max-w-3xl px-3 pb-3 pt-1 sm:px-4 sm:pb-4">
          <Composer ref={composer} streaming={streaming} onSend={send} onStop={stop} speaker={speaker} />
          <p className="mt-1.5 text-center text-[11px] text-ink-400">
            Genie checks your diet and allergies in code and always asks before ordering.
          </p>
        </div>
      </main>

      <aside className="hidden min-h-0 border-l border-white/5 bg-ink-900/60 lg:block">{panel}</aside>

      {/* Mobile: cart button + bottom sheet */}
      <button type="button" onClick={() => setCartOpen(true)} aria-label={`Open cart, ${cartCount} items`}
        className="accent-gradient fixed bottom-28 right-4 z-30 grid size-14 place-items-center rounded-full text-ink-950 shadow-xl shadow-coral/20 lg:hidden">
        <ShoppingCart size={22} />
        {cartCount > 0 && (
          <span className="absolute -right-1 -top-1 grid min-w-6 place-items-center rounded-full bg-ink-950 px-1.5 py-0.5 text-xs font-semibold text-ink-100 ring-2 ring-coral">
            {cartCount}
          </span>
        )}
      </button>
      {cartOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Cart">
          <div className="absolute inset-0 bg-black/60" onClick={() => setCartOpen(false)} />
          <div className="absolute inset-x-0 bottom-0 max-h-[85dvh] animate-rise overflow-y-auto rounded-t-3xl border-t border-white/10 bg-ink-900">
            <div className="flex justify-end px-3 pt-3">
              <button type="button" onClick={() => setCartOpen(false)} aria-label="Close cart"
                className="grid size-9 place-items-center rounded-xl text-ink-300 hover:bg-white/5"><X size={18} /></button>
            </div>
            {panel}
          </div>
        </div>
      )}
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMenuOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 max-w-[85vw] animate-rise border-r border-white/10 bg-ink-900">
            {sidebar(() => setMenuOpen(false))}
          </div>
        </div>
      )}
    </div>
  )
}
