import type { ReactNode } from 'react'
import { Logo } from '../components/ui/Logo'

export function AuthLayout({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-xl flex-col justify-center px-4 py-10">
      <Logo className="mb-8 text-lg" />
      <div className="glass animate-rise rounded-3xl p-6 shadow-2xl sm:p-8">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 text-sm text-ink-400">{subtitle}</p>
        <div className="mt-6">{children}</div>
      </div>
    </main>
  )
}

export function FormError({ message }: { message?: string }) {
  if (!message) return null
  return <p role="alert" className="rounded-xl border border-rose/30 bg-rose/10 px-3.5 py-2.5 text-sm text-rose">{message}</p>
}
