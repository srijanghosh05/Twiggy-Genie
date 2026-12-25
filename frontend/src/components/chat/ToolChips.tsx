import { useState } from 'react'
import type { ToolChip } from '../../lib/chat'
import { toolInfo } from '../../lib/format'

function Chip({ chip }: { chip: ToolChip }) {
  const [open, setOpen] = useState(false)
  const info = toolInfo(chip.name)
  const tone = chip.status === 'error'
    ? 'border-rose/30 bg-rose/5 text-rose'
    : chip.status === 'ok' ? 'border-white/10 bg-white/[0.03] text-ink-300' : 'border-saffron/30 bg-saffron/5 text-saffron'
  const args = Object.entries(chip.args)
  return (
    <li className="max-w-full">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className={`inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition hover:brightness-125 ${tone}`}
      >
        <span aria-hidden>{info.emoji}</span>
        <span className="font-medium">{info.label}</span>
        {chip.status === 'running' && <span aria-label="running" className="size-3 animate-spin rounded-full border-2 border-saffron/30 border-t-saffron" />}
        {chip.status === 'ok' && <span aria-label="succeeded" className="text-mint">✓</span>}
        {chip.status === 'error' && <span aria-label="failed">✗ {chip.errorCode}</span>}
      </button>
      {open && (
        <div className="mt-1.5 animate-rise rounded-lg border border-white/8 bg-ink-900/80 p-2.5 text-xs text-ink-300">
          <div className="mb-1 font-mono text-[11px] text-ink-400">{chip.name}</div>
          {args.length ? (
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
              {args.map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-ink-400">{k}</dt>
                  <dd className="break-all font-mono">{typeof v === 'string' ? v : JSON.stringify(v)}</dd>
                </div>
              ))}
            </dl>
          ) : <div className="text-ink-400">No arguments</div>}
          {chip.summary && <div className="mt-1.5 border-t border-white/5 pt-1.5">{chip.summary}</div>}
        </div>
      )}
    </li>
  )
}

export function ToolChips({ chips }: { chips: ToolChip[] }) {
  return (
    <ul aria-label="Tools Genie used" className="flex flex-wrap items-start gap-1.5">
      {chips.map((c) => <Chip key={c.id} chip={c} />)}
    </ul>
  )
}
