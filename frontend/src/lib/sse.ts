/** Server-Sent Events over fetch (EventSource can't send an Authorization header or POST).

The parser follows the SSE spec for what our backend sends: `event:` and `data:` fields,
events separated by a blank line, `:` comment lines ignored, LF / CRLF / CR line endings,
and chunks that split lines or events anywhere. */
import { rawRequest, type RequestOptions } from './api'

export interface SSEEvent {
  event: string
  data: string
}

export class SSEParser {
  private buffer = ''
  private event = ''
  private data: string[] = []

  /** Feed a decoded text chunk; returns the events it completed. */
  feed(chunk: string): SSEEvent[] {
    this.buffer += chunk
    const out: SSEEvent[] = []
    // A trailing CR may be the first half of CRLF: keep it until the next chunk.
    const lines = this.buffer.split(/\r\n|\n|\r(?!$)/)
    this.buffer = lines.pop() ?? ''
    for (const line of lines) {
      if (line === '') {
        if (this.data.length) out.push({ event: this.event || 'message', data: this.data.join('\n') })
        this.event = ''
        this.data = []
        continue
      }
      if (line.startsWith(':')) continue
      const colon = line.indexOf(':')
      const field = colon === -1 ? line : line.slice(0, colon)
      let value = colon === -1 ? '' : line.slice(colon + 1)
      if (value.startsWith(' ')) value = value.slice(1)
      if (field === 'event') this.event = value
      else if (field === 'data') this.data.push(value)
    }
    return out
  }

  /** End of stream: a held-back trailing CR is a line end after all. */
  finish(): SSEEvent[] {
    return this.buffer.endsWith('\r') ? this.feed('\n') : []
  }
}

/** Yield the events of a response body until it ends. An unfinished last event is dropped. */
export async function* readSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<SSEEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  const parser = new SSEParser()
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      yield* parser.feed(decoder.decode(value, { stream: true }))
    }
    yield* parser.feed(decoder.decode())
    yield* parser.finish()
  } finally {
    // Runs on early exit too (break, abort): stop the download.
    reader.cancel().catch(() => {})
  }
}

/** Open an SSE endpoint with the user's token and yield parsed JSON payloads. */
export async function* streamEvents<T = Record<string, unknown>>(
  path: string, opts: RequestOptions = {},
): AsyncGenerator<{ event: string; data: T }> {
  const res = await rawRequest(path, opts)
  if (!res.body) return
  for await (const ev of readSSE(res.body)) {
    let data: T
    try {
      data = JSON.parse(ev.data) as T
    } catch {
      continue // our server only sends JSON; skip anything else
    }
    yield { event: ev.event, data }
  }
}
