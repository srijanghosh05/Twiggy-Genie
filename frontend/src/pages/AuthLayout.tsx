import type { ReactNode } from 'react'
import { Bill, BillItems } from '../components/ui/Bill'
import { Logo } from '../components/ui/Logo'
import { ThemeToggle } from '../components/ui/ThemeToggle'
import { Totals } from '../components/ui/Totals'

const EXAMPLE = [
  { dish_id: 'a', name: 'Masala Dosa', qty: 2, line_total: 240 },
  { dish_id: 'b', name: 'Filter Coffee', qty: 1, line_total: 40 },
]

/** The headline and the example play together, once: you ask, the bill prints, you say yes. */
const BEATS = [{ text: 'Ask for food.', at: 200 }, { text: 'See the bill.', at: 1000 }, { text: 'Say yes.', at: 2200 }]
const at = (ms: number) => ({ animationDelay: `${ms}ms` })

/** Sign-in pages: what Genie does, shown on a banana leaf, next to the form. */
export function AuthLayout({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <aside className="on-leaf leaf-veins px-5 py-5 lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:justify-between lg:overflow-hidden lg:p-12">
        <Logo className="text-2xl" steaming />
        <div className="mx-auto hidden w-full max-w-md lg:block" role="img"
          aria-label="Example: you ask for dosas for two under 350 rupees. Genie shows a bill for 310 rupees and waits for your yes.">
          <p style={at(BEATS[0].at)} className="ml-auto w-fit max-w-[85%] origin-bottom-right animate-send rounded-2xl rounded-br-sm bg-turmeric px-4 py-2.5 text-lg leading-snug text-[#231a00]">
            Dosas for two under ₹350, no peanuts
          </p>
          <div className="mr-10 mt-5 -rotate-1">
            <Bill label="Example bill" print printDelay={BEATS[1].at}>
              <p className="border-b-2 border-dashed border-line px-5 pb-3 pt-5 text-center text-2xl font-bold leading-tight font-stretch-semi-condensed">Dosa Den</p>
              <div className="px-5 py-4"><BillItems items={EXAMPLE} /></div>
              <Totals subtotal={280} deliveryFee={30} total={310} className="mx-5 border-t-2 border-dashed border-line py-3" />
            </Bill>
          </div>
          <p style={at(BEATS[2].at)} className="ml-auto mt-4 w-fit origin-bottom-right animate-send rounded-2xl rounded-br-sm bg-turmeric px-4 py-2.5 text-lg leading-snug text-[#231a00]">
            yes
          </p>
        </div>
        <div className="hidden lg:block">
          <p className="max-w-xl text-5xl font-bold leading-[0.98] text-balance font-stretch-condensed xl:text-6xl">
            {BEATS.map((b) => <span key={b.text} style={at(b.at)} className="inline-block animate-send">{b.text}&nbsp;</span>)}
          </p>
          <p className="mt-3 max-w-md text-lg leading-snug text-muted">
            Order here, or from any AI assistant that supports MCP. Every order starts with a preview you can check.
          </p>
        </div>
      </aside>
      <main className="relative flex flex-col justify-center px-5 py-10 sm:px-10">
        <ThemeToggle className="absolute! right-3 top-3" />
        <div className="mx-auto w-full max-w-lg">
          <h1 className="text-4xl font-bold leading-tight font-stretch-semi-condensed">{title}</h1>
          <p className="mt-1 text-lg leading-snug text-muted">{subtitle}</p>
          <div className="mt-7">{children}</div>
        </div>
      </main>
    </div>
  )
}

export function FormError({ message }: { message?: string }) {
  if (!message) return null
  return <p role="alert" className="rounded-lg bg-danger/10 px-3.5 py-2.5 text-danger">{message}</p>
}
