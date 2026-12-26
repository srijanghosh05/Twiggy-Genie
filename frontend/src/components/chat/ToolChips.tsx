import { Check, X } from 'lucide-react'
import { createElement, useState } from 'react'
import type { ToolChip } from '../../lib/chat'
import { toolInfo } from '../../lib/format'
import { toolIcon } from '../../lib/toolIcons'

function Chip({ chip, live }: { chip: ToolChip; live: boolean }) {
  const [open, setOpen] = useState(false)
  const tone = chip.status === 'error' ? 'border-danger/40 text-danger' : 'border-line text-muted hover:text-fg'
  const args = Object.entries(chip.args)
  return (
    <li className={`max-w-full ${live ? 'animate-pop' : ''} ${open ? 'basis-full' : ''}`}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className={`inline-flex min-h-8 max-w-full items-center gap-1.5 rounded-md border bg-surface px-2 text-sm leading-none transition-colors ${tone}`}
      >
        {createElement(toolIcon(chip.name), { size: 14, 'aria-hidden': true, className: 'shrink-0' })}
        <span className="shrink-0 font-medium">{toolInfo(chip.name).label}</span>
        {!open && chip.status === 'ok' && chip.summary && (
          <span className="hidden max-w-56 truncate py-1 sm:inline">{chip.summary.replace(/^(preview|cart): /, '')}</span>
        )}
        {chip.status === 'running' && <span aria-label="running" className="size-3 shrink-0 animate-spin rounded-full border-2 border-line border-t-accent" />}
        {chip.status === 'ok' && <span role="img" aria-label="succeeded" className={`shrink-0 text-ok ${live ? 'animate-pop' : ''}`}><Check size={14} aria-hidden /></span>}
        {chip.status === 'error' && (
          <span aria-label="failed" className="inline-flex min-w-0 items-center gap-1"><X size={14} aria-hidden className="shrink-0" /> <span className="truncate py-1">{chip.errorCode}</span></span>
        )}
      </button>
      {open && (
        <div className="mt-1.5 animate-open rounded-md bg-sunken p-3 text-sm">
          <div className="mb-1.5 text-muted">Tool: <span className="font-medium text-fg">{chip.name}</span></div>
          {args.length ? (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5">
              {args.map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-muted">{k}</dt>
                  <dd className="break-words">{typeof v === 'string' ? v : JSON.stringify(v)}</dd>
                </div>
              ))}
            </dl>
          ) : <div className="text-muted">No arguments</div>}
          {chip.summary && <div className="mt-2 border-t border-line pt-2">{chip.summary}</div>}
        </div>
      )}
    </li>
  )
}

/** `live`: the chips are arriving now (not a reopened chat), so they pop in one by one. */
export function ToolChips({ chips, live = false }: { chips: ToolChip[]; live?: boolean }) {
  return (
    <ul aria-label="Tools Genie used" className="flex flex-wrap items-start gap-1.5">
      {chips.map((c) => <Chip key={c.id} chip={c} live={live} />)}
    </ul>
  )
}
