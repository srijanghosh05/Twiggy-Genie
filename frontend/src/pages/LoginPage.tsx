import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { Button } from '../components/ui/Button'
import { Field, PasswordInput } from '../components/ui/Field'
import { inputClass } from '../components/ui/inputClass'
import { usePageTitle } from '../hooks/usePageTitle'
import { ApiError } from '../lib/api'
import { AuthLayout, FormError } from './AuthLayout'

export function LoginPage() {
  usePageTitle('Log in')
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to={from} replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setErrors({})
    setFormError('')
    try {
      await login(email, password)
      navigate(from, { replace: true })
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
    <AuthLayout title="Welcome back" subtitle="Log in and tell Genie what you feel like eating.">
      <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
        <FormError message={formError} />
        <Field label="Email" error={errors.email}>
          {(p) => <input {...p} type="email" autoComplete="email" className={inputClass} value={email}
            onChange={(e) => setEmail(e.target.value)} required />}
        </Field>
        <Field label="Password" error={errors.password}>
          {(p) => <PasswordInput {...p} autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} required />}
        </Field>
        <Button type="submit" disabled={busy}>{busy ? 'Logging in…' : 'Log in'}</Button>
        <p className="text-muted">
          New here? <Link to="/signup" className="font-semibold text-accent underline underline-offset-2">Create an account</Link>
        </p>
      </form>
    </AuthLayout>
  )
}
