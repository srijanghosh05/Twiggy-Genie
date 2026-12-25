import type { Allergen, Diet, User } from './types'

export const CITIES = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'] as const

export const DIETS: { value: Diet; label: string; emoji: string }[] = [
  { value: 'veg', label: 'Veg', emoji: '🥦' },
  { value: 'jain', label: 'Jain', emoji: '🌿' },
  { value: 'eggetarian', label: 'Eggetarian', emoji: '🥚' },
  { value: 'nonveg', label: 'Non-veg', emoji: '🍗' },
]

export const ALLERGENS: { value: Allergen; label: string; emoji: string }[] = [
  { value: 'dairy', label: 'Dairy', emoji: '🥛' },
  { value: 'gluten', label: 'Gluten', emoji: '🌾' },
  { value: 'soy', label: 'Soy', emoji: '🫘' },
  { value: 'peanut', label: 'Peanut', emoji: '🥜' },
  { value: 'tree_nut', label: 'Tree nut', emoji: '🌰' },
  { value: 'egg', label: 'Egg', emoji: '🥚' },
  { value: 'shellfish', label: 'Shellfish', emoji: '🦐' },
]

export const BUDGET_MIN = 100
export const BUDGET_MAX = 3000
export const BUDGET_STEP = 50

export const dietInfo = (d: Diet) => DIETS.find((x) => x.value === d) ?? DIETS[0]
export const allergenEmoji = (a: Allergen) => ALLERGENS.find((x) => x.value === a)?.emoji ?? '⚠️'

export const rupees = (n: number) => `₹${n.toLocaleString('en-IN')}`

/** "🥦 Veg · 🚫🥜 · ₹500 · 📍 Bengaluru" */
export function profileSummary(u: Pick<User, 'diet' | 'allergens' | 'default_budget' | 'city'>): string {
  const diet = dietInfo(u.diet)
  const parts = [`${diet.emoji} ${diet.label}`]
  if (u.allergens.length) parts.push(`🚫${u.allergens.map(allergenEmoji).join('')}`)
  parts.push(rupees(u.default_budget), `📍 ${u.city}`)
  return parts.join(' · ')
}
