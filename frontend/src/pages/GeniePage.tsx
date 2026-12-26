import { ArrowDown, Menu, ShoppingCart } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useMatch, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { CartPanel } from '../components/cart/CartPanel'
import { Composer, type ComposerHandle } from '../components/chat/Composer'
import { EmptyChat } from '../components/chat/EmptyChat'
import { MessageView } from '../components/chat/MessageView'
import { Sidebar } from '../components/layout/Sidebar'
import { Bump } from '../components/ui/Bump'
import { Button } from '../components/ui/Button'
import { Logo } from '../components/ui/Logo'
import { Sheet } from '../components/ui/Sheet'
import { Spinner } from '../components/ui/Spinner'
import { useCart } from '../hooks/useCart'
import { usePageTitle } from '../hooks/usePageTitle'
import { useSpeaker } from '../hooks/useSpeech'
import { ApiError } from '../lib/api'
import {
  activePreview, applyEvent, assistantMessage, endInterrupted, fromHistory, orderedPreviews, plainText, userMessage,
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
  const [atBottom, setAtBottom] = useState(true) // else offer "Latest message"
  const [hour] = useState(() => new Date().getHours())

  usePageTitle(conversations?.find((c) => c.id === conversationId)?.title)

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
  const ordered = orderedPreviews(messages)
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
  const lastTop = useRef(0)
  useEffect(() => {
    const el = scroller.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [messages])
  // Cards load after their message (an order's status, say) and push the end down: follow it.
  const thread = useRef<HTMLDivElement>(null)
  const hasThread = messages.length > 0 && !loading
  useEffect(() => {
    if (!hasThread || !thread.current || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => {
      const el = scroller.current
      if (el && stick.current) el.scrollTop = el.scrollHeight
    })
    ro.observe(thread.current)
    return () => ro.disconnect()
  }, [hasThread])

  const toLatest = useCallback(() => {
    const el = scroller.current
    if (!el) return
    stick.current = true
    el.scrollTop = el.scrollHeight
  }, [])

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
    <div className="grid h-dvh lg:grid-cols-[264px_minmax(0,1fr)_320px] xl:grid-cols-[280px_minmax(0,1fr)_352px]">
      <aside className="on-leaf hidden min-h-0 bg-leaf lg:block">{sidebar()}</aside>

      <main className="flex min-h-0 min-w-0 flex-col">
        <header className="on-leaf flex items-center justify-between bg-leaf px-2 py-1.5 lg:hidden">
          <button type="button" onClick={() => setMenuOpen(true)} aria-label="Open menu"
            className="grid size-11 place-items-center rounded-lg hover:bg-sunken"><Menu size={22} aria-hidden /></button>
          <Link to="/"><Logo /></Link>
          <button type="button" onClick={() => setCartOpen(true)} aria-label={`Open cart, ${cartCount} items`}
            className="relative grid size-11 place-items-center rounded-lg hover:bg-sunken">
            <ShoppingCart size={22} aria-hidden />
            {cartCount > 0 && (
              <span className="absolute right-0 top-0 grid h-5 min-w-5 place-items-center rounded-full bg-turmeric px-1 text-sm font-bold leading-none text-[#231a00]">
                <Bump value={cartCount} />
              </span>
            )}
          </button>
        </header>

        <div className="relative min-h-0 flex-1">
          <div ref={scroller} className="h-full overflow-y-auto overflow-x-clip"
            onScroll={(e) => {
              const el = e.currentTarget
              // Only scrolling up lets go: new content also grows the gap below, without the user moving.
              if (el.scrollHeight - el.scrollTop - el.clientHeight < 120) stick.current = true
              else if (el.scrollTop < lastTop.current) stick.current = false
              lastTop.current = el.scrollTop
              setAtBottom(stick.current)
            }}>
            {loading && <div className="grid h-full place-items-center"><Spinner label="Loading chat" /></div>}
            {loadError && (
              <div className="mx-auto max-w-3xl space-y-4 px-4 py-10">
                <p className="text-lg text-danger">{loadError}</p>
                <Button variant="outline" onClick={newChat}>Start a new chat</Button>
              </div>
            )}
            {!loading && !loadError && messages.length === 0 && <EmptyChat user={user} onPick={send} hour={hour} />}
            {!loading && !loadError && messages.length > 0 && (
              <div ref={thread} className="mx-auto max-w-3xl space-y-7 px-4 py-7" aria-live="polite">
                {messages.map((m, i) => (
                  <MessageView key={m.key} message={m} activePreviewKey={active?.key ?? null}
                    previewStale={cartEdited} orderedPreviews={ordered} busy={streaming}
                    onConfirm={() => send('yes')} onChange={() => composer.current?.focus()}
                    onRetry={i === lastIdx && !streaming && retryText(i) ? () => send(retryText(i)!) : undefined} />
                ))}
              </div>
            )}
          </div>
          {!atBottom && messages.length > 0 && (
            <button type="button" onClick={toLatest}
              className="absolute bottom-2 left-1/2 inline-flex animate-appear min-h-9 -translate-x-1/2 items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 text-sm font-medium shadow-md hover:bg-sunken">
              <ArrowDown size={15} aria-hidden /> Latest message
            </button>
          )}
        </div>

        <div className="mx-auto w-full max-w-3xl px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-1 sm:px-4">
          <Composer ref={composer} streaming={streaming} onSend={send} onStop={stop} speaker={speaker} />
          <p className="mt-2 px-1 text-center text-sm leading-tight text-muted">
            Genie checks every dish against your diet and allergies, and always asks before ordering.
          </p>
        </div>
      </main>

      <aside className="hidden min-h-0 border-l border-line lg:block">{panel}</aside>

      {/* Phone: the cart and the menu open over the chat. */}
      {cartOpen && <Sheet label="Cart" side="bottom" onClose={() => setCartOpen(false)}>{panel}</Sheet>}
      {menuOpen && <Sheet label="Menu" side="left" onClose={() => setMenuOpen(false)}>{sidebar(() => setMenuOpen(false))}</Sheet>}
    </div>
  )
}
