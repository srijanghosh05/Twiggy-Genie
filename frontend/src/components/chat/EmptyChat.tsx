import { Mark } from '../ui/Logo'
import { greeting, starters } from '../../lib/starters'
import type { User } from '../../lib/types'

export function EmptyChat({ user, onPick, hour }: { user: User; onPick: (text: string) => void; hour: number }) {
  return (
    <div className="mx-auto flex min-h-full max-w-3xl flex-col justify-end gap-7 px-4 pb-6 pt-10">
      <div className="animate-appear">
        <Mark steaming className="mb-4 size-14 text-leaf sm:size-16 dark:text-turmeric" />
        <h1 className="text-5xl font-bold leading-[0.95] font-stretch-condensed sm:text-7xl">{greeting(hour, user.name)}</h1>
        <p className="mt-3 max-w-lg text-lg leading-snug text-muted">
          Tell Genie what you feel like eating. It keeps to your diet, allergies and budget, and shows you the bill before it orders.
        </p>
      </div>
      <ul className="divide-y divide-line border-y border-line" aria-label="Suggestions">
        {starters(hour, user).map((s, i) => (
          <li key={s.text} className="animate-send" style={{ animationDelay: `${120 + i * 70}ms` }}>
            <button type="button" onClick={() => onPick(s.text)}
              className="group flex min-h-13 w-full items-center gap-3 px-1 py-2 text-left text-lg leading-snug transition-colors hover:bg-sunken">
              <span aria-hidden className="w-7 shrink-0 text-center transition-transform duration-200 ease-spring group-hover:scale-125 group-hover:-rotate-12">{s.emoji}</span>
              <span>{s.text}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
