import { describe, expect, it } from 'vitest'
import {
  activePreview, applyEvent, assistantMessage, endInterrupted, fromHistory, orderedPreviews, plainText,
  type AssistantMessage, type ChatMessage,
} from './chat'
import type { GenieEvent, StoredMessage } from './genieTypes'
import { PREVIEW } from '../test/fixtures'


const run = (events: GenieEvent[]) => events.reduce(applyEvent, assistantMessage())
const kinds = (m: AssistantMessage) => m.blocks.map((b) => b.kind)

describe('applyEvent', () => {
  it('builds text, chips, preview, order and stats in stream order', () => {
    const m = run([
      { event: 'text_delta', data: { text: 'Let me ' } },
      { event: 'text_delta', data: { text: 'look.' } },
      { event: 'tool_call', data: { id: 'c1', name: 'search_restaurants', args: { query: 'dosa' } } },
      { event: 'tool_result', data: { id: 'c1', name: 'search_restaurants', ok: true, summary: '3 restaurants' } },
      { event: 'tool_call', data: { id: 'c2', name: 'add_to_cart', args: { dish_id: 'D9' } } },
      { event: 'tool_result', data: { id: 'c2', name: 'add_to_cart', ok: false, summary: 'ALLERGEN: peanut', error_code: 'ALLERGEN' } },
      { event: 'preview', data: { preview: PREVIEW } },
      { event: 'text_delta', data: { text: 'Shall I place it?' } },
      { event: 'order_placed', data: { order_id: 'O1' } },
      { event: 'done', data: { tool_calls: 2, latency_ms: 4200, input_tokens: 10, output_tokens: 5, cost_usd: 0.0004 } },
    ])
    expect(kinds(m)).toEqual(['text', 'tools', 'preview', 'text', 'order'])
    expect(m.blocks[0]).toEqual({ kind: 'text', text: 'Let me look.' })
    const chips = (m.blocks[1] as { chips: unknown[] }).chips
    expect(chips).toEqual([
      { id: 'c1', name: 'search_restaurants', args: { query: 'dosa' }, status: 'ok', summary: '3 restaurants', errorCode: undefined },
      { id: 'c2', name: 'add_to_cart', args: { dish_id: 'D9' }, status: 'error', summary: 'ALLERGEN: peanut', errorCode: 'ALLERGEN' },
    ])
    expect(m.streaming).toBe(false)
    expect(m.stats?.tool_calls).toBe(2)
  })

  it('replaces the loop text with a notice so it is not shown twice', () => {
    const m = run([
      { event: 'text_delta', data: { text: 'Here are some' } },
      { event: 'text_delta', data: { text: '\n\nThe AI model is busy right now. Please try again in a moment.' } },
      { event: 'error', data: { code: 'MODEL_UNAVAILABLE', message: 'The AI model is busy right now.' } },
    ])
    expect(m.blocks).toEqual([
      { kind: 'text', text: 'Here are some' },
      { kind: 'notice', code: 'MODEL_UNAVAILABLE', message: 'The AI model is busy right now.' },
    ])
    const timeout = run([
      { event: 'text_delta', data: { text: 'Sorry, that took too long and I had to stop.' } },
      { event: 'error', data: { code: 'TIMEOUT', message: 'Turn exceeded 90s' } },
    ])
    expect(kinds(timeout)).toEqual(['notice'])
  })

  it('keeps model text when the error carries no loop text', () => {
    const m = run([
      { event: 'text_delta', data: { text: 'Working on it' } },
      { event: 'tool_call', data: { id: 'c1', name: 'view_cart', args: {} } },
      { event: 'error', data: { code: 'TIMEOUT', message: 'x' } },
    ])
    expect(m.blocks[0]).toEqual({ kind: 'text', text: 'Working on it' })
    const agent = run([{ event: 'text_delta', data: { text: 'Hi' } }, { event: 'error', data: { code: 'AGENT_ERROR', message: 'boom' } }])
    expect(kinds(agent)).toEqual(['text', 'notice'])
  })

  it('shows gate_blocked as a notice', () => {
    const m = run([{ event: 'gate_blocked', data: { reason: 'Say yes after the preview' } }])
    expect(m.blocks).toEqual([{ kind: 'notice', code: 'GATE_BLOCKED', message: 'Say yes after the preview' }])
  })
})

describe('endInterrupted', () => {
  it('marks running chips stopped and ends the turn', () => {
    const m = endInterrupted(run([
      { event: 'tool_call', data: { id: 'c1', name: 'get_menu', args: {} } },
    ]), 'STOPPED', 'Stopped')
    expect(m.streaming).toBe(false)
    expect(m.blocks).toEqual([
      { kind: 'tools', chips: [{ id: 'c1', name: 'get_menu', args: {}, status: 'error', errorCode: 'STOPPED' }] },
      { kind: 'notice', code: 'STOPPED', message: 'Stopped' },
    ])
  })
})

const stored = (id: number, role: StoredMessage['role'], content: Record<string, unknown>, text: string | null = null): StoredMessage =>
  ({ id, role, content, text, created_at: '2026-12-25T10:00:00Z' })

describe('fromHistory', () => {
  it('rebuilds a turn with chips, preview, order and notices', () => {
    const msgs = fromHistory([
      stored(1, 'user', { text: 'dosa please' }, 'dosa please'),
      stored(2, 'model', { role: 'model', parts: [
        { text: 'thinking', thought: true },
        { function_call: { id: 'f1', name: 'preview_order', args: {} } },
        { function_call: { id: 'f2', name: 'place_order', args: { confirmation_id: 'x' } } },
      ] }),
      stored(3, 'tool', { results: [
        { id: 'f1', name: 'preview_order', ok: true, result: PREVIEW },
        { id: 'f2', name: 'place_order', ok: false, error_code: 'GATE_BLOCKED', error: 'GATE_BLOCKED: no yes yet' },
      ] }),
      stored(4, 'model', { role: 'model', parts: [{ text: 'Shall I?' }] }, 'Shall I?'),
      stored(5, 'user', { text: 'yes' }, 'yes'),
      stored(6, 'model', { role: 'model', parts: [{ function_call: { name: 'place_order', args: {} } }] }),
      stored(7, 'tool', { results: [{ name: 'place_order', ok: true, result: { id: 'O9', status: 'PLACED' } }] }),
      stored(8, 'model', { role: 'model', parts: [{ text: 'Stopped.' }], notice: 'STOPPED' }, 'Stopped.'),
    ])
    expect(msgs.map((m) => m.role)).toEqual(['user', 'assistant', 'user', 'assistant'])
    const first = msgs[1] as AssistantMessage
    expect(kinds(first)).toEqual(['tools', 'preview', 'notice', 'text'])
    expect((first.blocks[0] as { chips: { status: string; summary?: string }[] }).chips.map((c) => [c.status, c.summary]))
      .toEqual([['ok', 'preview: ₹270, ETA 31 min'], ['error', 'GATE_BLOCKED: no yes yet']])
    expect(first.blocks[2]).toEqual({ kind: 'notice', code: 'GATE_BLOCKED', message: 'no yes yet' })
    const second = msgs[3] as AssistantMessage
    expect(second.blocks).toEqual([
      { kind: 'tools', chips: [expect.objectContaining({ name: 'place_order', status: 'ok', summary: 'order O9: PLACED' })] },
      { kind: 'order', orderId: 'O9' },
      { kind: 'notice', code: 'STOPPED', message: 'Stopped.' },
    ])
    // the preview is followed by an order, so it can't be confirmed again
    expect(activePreview(msgs)).toBeNull()
  })
})

describe('activePreview / plainText', () => {
  it('finds the latest preview without an order after it', () => {
    const a = run([{ event: 'preview', data: { preview: PREVIEW } }])
    const b = run([{ event: 'text_delta', data: { text: '**Total** ₹270' } }, { event: 'preview', data: { preview: { ...PREVIEW, total: 300 } } }])
    const msgs: ChatMessage[] = [a, b]
    expect(activePreview(msgs)).toEqual({ key: `${b.key}:1`, preview: expect.objectContaining({ total: 300 }) })
    expect(plainText(b)).toBe('Total ₹270')
  })
})

describe('orderedPreviews', () => {
  it('marks only the latest preview before each order', () => {
    const preview = { kind: 'preview' as const, preview: PREVIEW }
    const msg = (key: string, blocks: AssistantMessage['blocks']): ChatMessage => ({ role: 'assistant', key, blocks, streaming: false })
    const chat = [
      msg('a', [preview]), msg('b', [{ kind: 'text', text: 'Updated.' }, preview]),
      msg('c', [{ kind: 'order', orderId: 'O1' }]), msg('d', [preview]),
    ]
    expect([...orderedPreviews(chat)]).toEqual(['b:1'])
    expect(orderedPreviews(chat.slice(0, 2)).size).toBe(0)
  })
})
