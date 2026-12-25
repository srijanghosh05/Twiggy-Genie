import { describe, expect, it } from 'vitest'
import { readSSE, SSEParser, streamEvents } from './sse'
import { mockFetch, sseResponse } from '../test/utils'

describe('SSEParser', () => {
  it('parses complete events', () => {
    const p = new SSEParser()
    expect(p.feed('event: text_delta\ndata: {"text":"Hi"}\n\nevent: done\ndata: {}\n\n')).toEqual([
      { event: 'text_delta', data: '{"text":"Hi"}' },
      { event: 'done', data: '{}' },
    ])
  })

  it('handles chunks that split lines and events anywhere', () => {
    const raw = 'event: a\ndata: {"x":1}\n\nevent: b\ndata: {"y":"two words"}\n\n'
    for (let size = 1; size <= raw.length; size++) {
      const p = new SSEParser()
      const out = []
      for (let i = 0; i < raw.length; i += size) out.push(...p.feed(raw.slice(i, i + size)))
      expect(out, `chunk size ${size}`).toEqual([
        { event: 'a', data: '{"x":1}' },
        { event: 'b', data: '{"y":"two words"}' },
      ])
    }
  })

  it('accepts CRLF and CR line endings, including a CRLF split across chunks', () => {
    const p = new SSEParser()
    expect([...p.feed('event: a\r'), ...p.feed('\ndata: 1\r\n\r\n')]).toEqual([{ event: 'a', data: '1' }])
    // a trailing CR is held back (it may be half of a CRLF) until more text or the end
    expect(p.feed('data: 2\r\r')).toEqual([])
    expect(p.finish()).toEqual([{ event: 'message', data: '2' }])
    expect(p.feed('data: 3\r\rdata: 4\n\n')).toEqual([{ event: 'message', data: '3' }, { event: 'message', data: '4' }])
  })

  it('joins multi-line data, ignores comments and unknown fields, keeps colons in values', () => {
    const p = new SSEParser()
    expect(p.feed(': heartbeat\nid: 7\nevent: x\ndata: line 1\ndata: a:b\n\n')).toEqual([
      { event: 'x', data: 'line 1\na:b' },
    ])
  })

  it('does not emit an event without data, nor an unfinished one', () => {
    const p = new SSEParser()
    expect(p.feed('event: lonely\n\nevent: half\ndata: {}')).toEqual([])
  })
})

describe('readSSE / streamEvents', () => {
  it('reads a byte stream with multi-byte characters split across chunks', async () => {
    const bytes = new TextEncoder().encode('event: t\ndata: {"text":"₹500 🍛"}\n\n')
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        for (let i = 0; i < bytes.length; i += 3) c.enqueue(bytes.slice(i, i + 3))
        c.close()
      },
    })
    const out = []
    for await (const ev of readSSE(body)) out.push(ev)
    expect(out).toEqual([{ event: 't', data: '{"text":"₹500 🍛"}' }])
  })

  it('parses JSON payloads and posts with the token', async () => {
    localStorage.setItem('twiggy.token', 'tok')
    const calls = mockFetch({
      'POST /api/genie/conversations/c1/messages': () => sseResponse([['text_delta', { text: 'Hi' }], ['done', { tool_calls: 0 }]]),
    })
    const out = []
    for await (const ev of streamEvents('/api/genie/conversations/c1/messages', { body: { text: 'hello' } })) out.push(ev)
    expect(out).toEqual([{ event: 'text_delta', data: { text: 'Hi' } }, { event: 'done', data: { tool_calls: 0 } }])
    expect(calls[0].body).toEqual({ text: 'hello' })
    expect(calls[0].headers.Authorization).toBe('Bearer tok')
  })

  it('throws the API error for a non-2xx response before streaming', async () => {
    mockFetch({})
    await expect(async () => {
      for await (const _ of streamEvents('/api/genie/conversations/nope/messages', { body: { text: 'x' } })) void _
    }).rejects.toMatchObject({ code: 'NOT_FOUND' })
  })
})
