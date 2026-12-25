import { greeting, starters } from '../../lib/starters'
import type { User } from '../../lib/types'

export function EmptyChat({ user, onPick, hour }: { user: User; onPick: (text: string) => void; hour: number }) {
  return (
    <div className="mx-auto flex h-full max-w-2xl flex-col items-center justify-center gap-8 px-4 py-10 text-center">
      <div className="space-y-2">
        <div aria-hidden className="text-5xl">🧞</div>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
          <span className="accent-text">{greeting(hour, user.name)}</span>
        </h1>
        <p className="text-ink-400">What are you in the mood for? I'll respect your diet, allergies and budget.</p>
      </div>
      <ul className="grid w-full gap-2 sm:grid-cols-2" aria-label="Suggestions">
        {starters(hour, user).map((s) => (
          <li key={s.text}>
            <button type="button" onClick={() => onPick(s.text)}
              className="glass flex w-full items-start gap-2 rounded-xl px-3.5 py-3 text-left text-sm text-ink-300 transition hover:border-saffron/30 hover:text-ink-100">
              <span aria-hidden>{s.emoji}</span>
              <span>{s.text}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
