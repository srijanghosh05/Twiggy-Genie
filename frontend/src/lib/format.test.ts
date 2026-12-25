import { describe, expect, it } from 'vitest'
import { ago, budgetTone, formatStats, parseTime } from './format'

describe('format', () => {
  it('reads API times as UTC, with or without a zone', () => {
    const utc = Date.UTC(2026, 11, 25, 8, 30)
    expect(parseTime('2026-12-25T08:30:00').getTime()).toBe(utc)
    expect(parseTime('2026-12-25T08:30:00.000000').getTime()).toBe(utc)
    expect(parseTime('2026-12-25T08:30:00+00:00').getTime()).toBe(utc)
    expect(parseTime('2026-12-25T14:00:00+05:30').getTime()).toBe(utc)
    expect(parseTime('2026-12-25T08:30:00Z').getTime()).toBe(utc)
  })

  it('says how long ago', () => {
    const now = Date.UTC(2026, 11, 25, 12, 0)
    expect(ago('2026-12-25T11:59:30', now)).toBe('just now')
    expect(ago('2026-12-25T11:55:00+00:00', now)).toBe('5 min ago')
    expect(ago('2026-12-25T09:00:00Z', now)).toBe('3 h ago')
  })

  it('formats stats and budget tones', () => {
    expect(formatStats({ tool_calls: 3, latency_ms: 4210, input_tokens: 1, output_tokens: 1, cost_usd: 0.00041 })).toBe('3 tools · 4.2 s · $0.0004')
    expect(formatStats({ tool_calls: 1, latency_ms: 900, input_tokens: 0, output_tokens: 0, cost_usd: 0 })).toBe('1 tool · 0.9 s · $0.0000')
    expect([budgetTone(400, 500), budgetTone(401, 500), budgetTone(500, 500), budgetTone(501, 500)]).toEqual(['ok', 'near', 'near', 'over'])
  })
})
