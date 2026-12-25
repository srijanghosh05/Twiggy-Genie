import { ArrowLeft } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { ProfileFields } from '../components/profile/ProfileFields'
import { Button } from '../components/ui/Button'
import { Logo } from '../components/ui/Logo'
import { useToast } from '../components/ui/Toast'
import { ApiError } from '../lib/api'
import { profileSummary } from '../lib/profile'
import type { ProfileInput, User } from '../lib/types'
import { FormError } from './AuthLayout'
import { checkProfile } from './profileForm'

const toInput = (u: User): ProfileInput => ({
  name: u.name, city: u.city, address: u.address, diet: u.diet,
  allergens: [...u.allergens], default_budget: u.default_budget,
})

export function ProfilePage() {
  const { user, updateProfile } = useAuth()
  const toast = useToast()
  const [form, setForm] = useState<ProfileInput>(() => toInput(user!))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setFormError('')
    const local = checkProfile(form)
    setErrors(local)
    if (Object.keys(local).length) return
    setBusy(true)
    try {
      const saved = await updateProfile({ ...form, name: form.name.trim() })
      setForm(toInput(saved))
      toast('Profile updated. Genie will use it from your next message.', 'success')
    } catch (err) {
      if (err instanceof ApiError) {
        setErrors(err.fields)
        if (!Object.keys(err.fields).length) setFormError(err.message)
      } else setFormError('Something went wrong. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto w-full max-w-2xl px-4 py-8">
      <div className="mb-8 flex items-center justify-between">
        <Link to="/" className="inline-flex items-center gap-2 text-sm text-ink-300 hover:text-ink-100">
          <ArrowLeft className="size-4" aria-hidden /> Back to Genie
        </Link>
        <Logo />
      </div>
      <div className="glass animate-rise rounded-3xl p-6 sm:p-8">
        <h1 className="text-2xl font-semibold tracking-tight">Your profile</h1>
        <p className="mt-1 text-sm text-ink-400">{profileSummary(user!)}{user!.email ? ` · ${user!.email}` : ''}</p>
        <form onSubmit={submit} className="mt-6 flex flex-col gap-5" noValidate>
          <FormError message={formError} />
          <ProfileFields value={form} onChange={setForm} errors={errors} />
          <div className="flex justify-end">
            <Button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save changes'}</Button>
          </div>
        </form>
      </div>
    </main>
  )
}
