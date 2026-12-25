import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, setUnauthorizedHandler, tokenStore } from '../lib/api'
import type { AuthResponse, ProfileInput, SignupInput, User } from '../lib/types'

interface AuthState {
  user: User | null
  /** True while the stored token is being checked on first load. */
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  signup: (input: SignupInput) => Promise<void>
  updateProfile: (changes: Partial<ProfileInput>) => Promise<User>
  logout: () => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(() => tokenStore.get() !== null)

  const logout = useCallback(() => {
    tokenStore.clear()
    setUser(null)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null))   // token already cleared by the client
    return () => setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    if (!tokenStore.get()) return
    let alive = true
    api<User>('/auth/me')
      .then((u) => alive && setUser(u))
      .catch(() => alive && logout())
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [logout])

  const accept = useCallback((r: AuthResponse) => {
    tokenStore.set(r.access_token)
    setUser(r.user)
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    accept(await api<AuthResponse>('/auth/login', { body: { email, password }, auth: false }))
  }, [accept])

  const signup = useCallback(async (input: SignupInput) => {
    accept(await api<AuthResponse>('/auth/signup', { body: input, auth: false }))
  }, [accept])

  const updateProfile = useCallback(async (changes: Partial<ProfileInput>) => {
    const u = await api<User>('/auth/me', { method: 'PATCH', body: changes })
    setUser(u)
    return u
  }, [])

  const value = useMemo(() => ({ user, loading, login, signup, updateProfile, logout }),
    [user, loading, login, signup, updateProfile, logout])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
