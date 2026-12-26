import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { ProfileFields } from '../components/profile/ProfileFields'
import { Button } from '../components/ui/Button'
import { Field, PasswordInput } from '../components/ui/Field'
import { inputClass } from '../components/ui/inputClass'
import { usePageTitle } from '../hooks/usePageTitle'
import { ApiError } from '../lib/api'
import type { ProfileInput } from '../lib/types'
import { AuthLayout, FormError } from './AuthLayout'
import { checkProfile } from './profileForm'

export function SignupPage() {
  usePageTitle('Create an account')
  const { user, signup } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [profile, setProfile] = useState<ProfileInput>({
    name: '', city: 'Bengaluru', address: '', diet: 'veg', allergens: [], default_budget: 500,
  })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/" replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setFormError('')
    const local = checkProfile(profile)
    if (password.length < 8) local.password = 'Use at least 8 characters'
    setErrors(local)
    if (Object.keys(local).length) return
    setBusy(true)
    try {
      await signup({ ...profile, name: profile.name.trim(), email, password })
      navigate('/', { replace: true })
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
    <AuthLayout title="Create your account" subtitle="Genie uses your diet, allergies and budget on every order.">
      <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
        <FormError message={formError} />
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Email" error={errors.email}>
            {(p) => <input {...p} type="email" autoComplete="email" className={inputClass} value={email}
              onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <Field label="Password" error={errors.password} hint="At least 8 characters">
            {(p) => <PasswordInput {...p} autoComplete="new-password" value={password}
              onChange={(e) => setPassword(e.target.value)} />}
          </Field>
        </div>
        <ProfileFields value={profile} onChange={setProfile} errors={errors} />
        <Button type="submit" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</Button>
        <p className="text-muted">
          Already have an account? <Link to="/login" className="font-semibold text-accent underline underline-offset-2">Log in</Link>
        </p>
      </form>
    </AuthLayout>
  )
}
