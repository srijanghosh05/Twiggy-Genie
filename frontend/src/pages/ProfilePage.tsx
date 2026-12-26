import { useState, type FormEvent } from 'react'
import { useAuth } from '../auth/AuthContext'
import { PageShell } from '../components/layout/PageShell'
import { ProfileFields } from '../components/profile/ProfileFields'
import { Button } from '../components/ui/Button'
import { useToast } from '../components/ui/Toast'
import { usePageTitle } from '../hooks/usePageTitle'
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
  usePageTitle('Your profile')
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
    <PageShell>
      <div className="max-w-xl">
        <h1 className="text-4xl font-bold leading-tight font-stretch-semi-condensed">Your profile</h1>
        <p className="mt-1 text-muted">{profileSummary(user!)}</p>
        {user!.email && <p className="text-muted">Signed in as {user!.email}</p>}
        <form onSubmit={submit} className="mt-7 flex flex-col gap-5" noValidate>
          <FormError message={formError} />
          <ProfileFields value={form} onChange={setForm} errors={errors} />
          <div>
            <Button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save changes'}</Button>
          </div>
        </form>
      </div>
    </PageShell>
  )
}
