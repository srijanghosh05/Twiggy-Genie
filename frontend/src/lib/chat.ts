/** Chat state: the messages the Genie screen shows, built either live from SSE events
(applyEvent) or from a stored conversation (fromHistory). Pure functions, unit-tested. */
import type { GenieEvent, Preview, StoredMessage, TurnStats } from './genieTypes'

export type ChipStatus = 'running' | 'ok' | 'error'

export interface ToolChip {
  id: string
  name: string
  args: Record<string, unknown>
  status: ChipStatus
  summary?: string
  errorCode?: string
}

/** Loop notices (not model text). STOPPED is added by the client when the user stops. */
export type NoticeCode =
  | 'GATE_BLOCKED' | 'MODEL_UNAVAILABLE' | 'TIMEOUT' | 'TOOL_LIMIT' | 'STOPPED'
  | 'LLM_NOT_CONFIGURED' | 'AGENT_ERROR' | 'NETWORK'

export type Block =
  | { kind: 'text'; text: string }
  | { kind: 'tools'; chips: ToolChip[] }
  | { kind: 'preview'; preview: Preview }
  | { kind: 'order'; orderId: string }
  | { kind: 'notice'; code: NoticeCode; message: string }

export interface UserMessage {
  role: 'user'
  key: string
  text: string
}

export interface AssistantMessage {
  role: 'assistant'
  key: string
  blocks: Block[]
  streaming: boolean
  stats?: TurnStats
  /** The previous event was a text_delta (see the notice handling in applyEvent). */
  lastDelta?: number
}

export type ChatMessage = UserMessage | AssistantMessage

/** Error codes for which the backend streams its own fixed text right before the error
event. The notice replaces that text, so it isn't shown twice. */
const LOOP_TEXT_CODES = new Set(['MODEL_UNAVAILABLE', 'TIMEOUT', 'TOOL_LIMIT'])

/** Messages rebuilt from a stored chat have keys starting with this. */
export const HISTORY_KEY = 'h-'

let keySeq = 0
export const newKey = (p: string) => `${p}-${Date.now().toString(36)}-${++keySeq}`

export function userMessage(text: string): UserMessage {
  return { role: 'user', key: newKey('u'), text }
}

export function assistantMessage(): AssistantMessage {
  return { role: 'assistant', key: newKey('a'), blocks: [], streaming: true }
}

function withLast(blocks: Block[], kind: Block['kind']): Block | undefined {
  const last = blocks[blocks.length - 1]
  return last?.kind === kind ? last : undefined
}

function mapChip(blocks: Block[], id: string, fn: (c: ToolChip) => ToolChip): Block[] {
  return blocks.map((b) => (b.kind === 'tools' ? { ...b, chips: b.chips.map((c) => (c.id === id ? fn(c) : c)) } : b))
}

/** Apply one SSE event to the assistant message being streamed. */
export function applyEvent(msg: AssistantMessage, ev: GenieEvent): AssistantMessage {
  let blocks = msg.blocks
  let lastDelta: number | undefined
  switch (ev.event) {
    case 'text_delta': {
      const text = ev.data.text
      if (!text) return msg
      const last = withLast(blocks, 'text')
      blocks = last && last.kind === 'text'
        ? [...blocks.slice(0, -1), { kind: 'text', text: last.text + text }]
        : [...blocks, { kind: 'text', text }]
      lastDelta = text.length
      break
    }
    case 'tool_call': {
      const chip: ToolChip = { id: ev.data.id, name: ev.data.name, args: ev.data.args ?? {}, status: 'running' }
      const last = withLast(blocks, 'tools')
      blocks = last && last.kind === 'tools'
        ? [...blocks.slice(0, -1), { kind: 'tools', chips: [...last.chips, chip] }]
        : [...blocks, { kind: 'tools', chips: [chip] }]
      break
    }
    case 'tool_result':
      blocks = mapChip(blocks, ev.data.id, (c) => ({
        ...c, status: ev.data.ok ? 'ok' : 'error', summary: ev.data.summary, errorCode: ev.data.error_code,
      }))
      break
    case 'preview':
      blocks = [...blocks, { kind: 'preview', preview: ev.data.preview }]
      break
    case 'order_placed':
      if (ev.data.order_id) blocks = [...blocks, { kind: 'order', orderId: ev.data.order_id }]
      break
    case 'gate_blocked':
      blocks = [...blocks, { kind: 'notice', code: 'GATE_BLOCKED', message: ev.data.reason }]
      break
    case 'error': {
      const code = (ev.data.code || 'AGENT_ERROR') as NoticeCode
      if (LOOP_TEXT_CODES.has(code) && msg.lastDelta) blocks = trimLastText(blocks, msg.lastDelta)
      blocks = [...blocks, { kind: 'notice', code, message: ev.data.message }]
      break
    }
    case 'done':
      return { ...msg, stats: ev.data, streaming: false, lastDelta: undefined }
    case 'cart':
      return msg // the cart panel handles it
  }
  return { ...msg, blocks, lastDelta }
}

function trimLastText(blocks: Block[], n: number): Block[] {
  const last = blocks[blocks.length - 1]
  if (last?.kind !== 'text') return blocks
  const text = last.text.slice(0, -n).trimEnd()
  return text ? [...blocks.slice(0, -1), { kind: 'text', text }] : blocks.slice(0, -1)
}

/** The user pressed Stop (or the stream broke): running chips become STOPPED, the turn ends. */
export function endInterrupted(msg: AssistantMessage, code: 'STOPPED' | 'NETWORK', message: string): AssistantMessage {
  const blocks = msg.blocks.map((b) => (b.kind === 'tools'
    ? { ...b, chips: b.chips.map((c) => (c.status === 'running' ? { ...c, status: 'error' as const, errorCode: code } : c)) }
    : b))
  return { ...msg, blocks: [...blocks, { kind: 'notice', code, message }], streaming: false, lastDelta: undefined }
}

// ---------- stored history -> messages ----------

interface StoredPart {
  text?: string
  thought?: boolean
  function_call?: { id?: string; name: string; args?: Record<string, unknown> }
}

interface StoredResult {
  id?: string | null
  name: string
  ok: boolean
  result?: unknown
  error_code?: string
  error?: string
}

/** A short line for a stored tool result (the live stream sends the server's summary). */
export function storedSummary(r: StoredResult): string {
  if (!r.ok) return r.error ?? r.error_code ?? 'failed'
  const res = (r.result ?? {}) as Record<string, unknown>
  const count = (k: string) => (Array.isArray(res[k]) ? (res[k] as unknown[]).length : 0)
  switch (r.name) {
    case 'search_restaurants': return `${count('restaurants')} restaurants`
    case 'get_menu': return `${count('dishes')} dishes at ${(res.restaurant as { name?: string })?.name ?? '?'}`
    case 'preview_order': return `preview: ₹${res.total}, ETA ${res.eta_minutes} min`
    case 'place_order': case 'track_order': case 'cancel_order': return `order ${res.id}: ${res.status}`
    case 'list_orders': return `${count('orders')} orders`
    case 'get_profile': return `${res.diet}, ${res.city}, budget ₹${res.budget}`
    default:
      if (Array.isArray(res.items)) {
        const qty = (res.items as { qty: number }[]).reduce((s, i) => s + i.qty, 0)
        return `cart: ${qty} items, ₹${res.total}`
      }
      return 'ok'
  }
}

/** Rebuild the chat from stored messages: one assistant message per user turn. */
export function fromHistory(stored: StoredMessage[]): ChatMessage[] {
  const out: ChatMessage[] = []
  let current: AssistantMessage | null = null
  const assistant = () => {
    if (!current) {
      current = { role: 'assistant', key: `${HISTORY_KEY}a-${out.length}`, blocks: [], streaming: false }
      out.push(current)
    }
    return current
  }
  const push = (b: Block) => {
    const a = assistant()
    a.blocks = [...a.blocks, b]
  }

  for (const m of stored) {
    if (m.role === 'user') {
      current = null
      out.push({ role: 'user', key: `${HISTORY_KEY}u-${m.id}`, text: m.text ?? '' })
    } else if (m.role === 'model') {
      const notice = m.content.notice as NoticeCode | undefined
      if (notice) {
        push({ kind: 'notice', code: notice, message: m.text ?? '' })
        continue
      }
      for (const p of (m.content.parts ?? []) as StoredPart[]) {
        if (p.text && !p.thought) {
          const a = assistant()
          const last = a.blocks[a.blocks.length - 1]
          if (last?.kind === 'text') a.blocks = [...a.blocks.slice(0, -1), { kind: 'text', text: last.text + p.text }]
          else push({ kind: 'text', text: p.text })
        } else if (p.function_call) {
          const fc = p.function_call
          const chip: ToolChip = { id: fc.id ?? `${m.id}-${fc.name}`, name: fc.name, args: fc.args ?? {}, status: 'running' }
          const a = assistant()
          const last = a.blocks[a.blocks.length - 1]
          if (last?.kind === 'tools') a.blocks = [...a.blocks.slice(0, -1), { kind: 'tools', chips: [...last.chips, chip] }]
          else push({ kind: 'tools', chips: [chip] })
        }
      }
    } else if (m.role === 'tool') {
      const a = assistant()
      const results = ((m.content.results ?? []) as StoredResult[])
      for (const r of results) {
        // Match by id, else the first still-running chip with that name.
        const match = (c: ToolChip) => c.status === 'running' && (r.id ? c.id === r.id : c.name === r.name)
        let done = false
        a.blocks = a.blocks.map((b) => {
          if (b.kind !== 'tools' || done) return b
          const i = b.chips.findIndex(match)
          if (i === -1) return b
          done = true
          const chips = [...b.chips]
          chips[i] = { ...chips[i], status: r.ok ? 'ok' : 'error', summary: storedSummary(r), errorCode: r.error_code }
          return { ...b, chips }
        })
        if (r.ok && r.name === 'preview_order' && r.result) push({ kind: 'preview', preview: r.result as Preview })
        if (r.ok && r.name === 'place_order' && (r.result as { id?: string })?.id) {
          push({ kind: 'order', orderId: (r.result as { id: string }).id })
        }
        if (!r.ok && r.error_code === 'GATE_BLOCKED') {
          push({ kind: 'notice', code: 'GATE_BLOCKED', message: (r.error ?? '').replace(/^GATE_BLOCKED:\s*/, '') })
        }
      }
    }
  }
  return out
}

/** The most recent preview that can still be acted on: no order placed after it.
Returns the key of its message and the preview. */
export function activePreview(messages: ChatMessage[]): { key: string; preview: Preview } | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i]
    if (m.role !== 'assistant') continue
    for (let j = m.blocks.length - 1; j >= 0; j--) {
      const b = m.blocks[j]
      if (b.kind === 'order') return null
      if (b.kind === 'preview') return { key: `${m.key}:${j}`, preview: b.preview }
    }
  }
  return null
}

/** Keys ("<msgKey>:<blockIndex>") of the previews an order was placed from: the latest one before each order. */
export function orderedPreviews(messages: ChatMessage[]): Set<string> {
  const keys = new Set<string>()
  let latest: string | null = null
  for (const m of messages) {
    if (m.role !== 'assistant') continue
    m.blocks.forEach((b, i) => {
      if (b.kind === 'preview') latest = `${m.key}:${i}`
      else if (b.kind === 'order' && latest) {
        keys.add(latest)
        latest = null
      }
    })
  }
  return keys
}

/** Plain text of an assistant message (for speech). */
export function plainText(msg: AssistantMessage): string {
  return msg.blocks.filter((b) => b.kind === 'text').map((b) => (b as { text: string }).text).join(' ')
    .replace(/[*_`#>]/g, '').replace(/\s+/g, ' ').trim()
}
