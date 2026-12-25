import type { ProfileInput } from '../lib/types'

/** Quick checks before calling the API; the server still validates everything. */
export function checkProfile(p: ProfileInput): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!p.name.trim()) errors.name = 'Tell us your name'
  if (!Number.isFinite(p.default_budget) || p.default_budget <= 0) errors.default_budget = 'Enter a budget above ₹0'
  return errors
}
