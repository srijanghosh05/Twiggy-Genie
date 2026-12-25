/** Greeting and starter prompts for an empty chat, by time of day and the user's profile.
Suggestions never name food the user's diet rules out; Genie's guardrails still apply. */
import { rupees } from './profile'
import type { User } from './types'

export type Daypart = 'morning' | 'afternoon' | 'evening' | 'night'

export function daypart(hour: number): Daypart {
  if (hour >= 5 && hour < 12) return 'morning'
  if (hour >= 12 && hour < 17) return 'afternoon'
  if (hour >= 17 && hour < 22) return 'evening'
  return 'night'
}

export function greeting(hour: number, name: string): string {
  const first = name.trim().split(/\s+/)[0] || 'there'
  const word = { morning: 'Good morning', afternoon: 'Good afternoon', evening: 'Good evening', night: 'Up late' }[daypart(hour)]
  return `${word}, ${first}`
}

type Pick4 = { emoji: string; text: string }

const MEAT = { morning: 'egg bhurji', afternoon: 'chicken biryani', evening: 'butter chicken', night: 'chicken rolls' }
const VEG = { morning: 'masala dosa', afternoon: 'veg thali', evening: 'paneer tikka', night: 'veg momos' }

export function starters(hour: number, user: Pick<User, 'diet' | 'default_budget' | 'city' | 'allergens'>): Pick4[] {
  const part = daypart(hour)
  const budget = user.default_budget
  const meatOk = user.diet === 'nonveg' || (user.diet === 'eggetarian' && part === 'morning')
  const dish = meatOk ? MEAT[part] : VEG[part]
  const meal = { morning: 'breakfast', afternoon: 'lunch', evening: 'dinner', night: 'a late-night snack' }[part]
  const half = Math.max(100, Math.round(budget / 2 / 50) * 50)
  const list: Pick4[] = [
    { emoji: '⚡', text: `Fastest ${meal} near me under ${rupees(half)}` },
    { emoji: '🍽️', text: `I feel like ${dish}. What's good?` },
    { emoji: '⭐', text: `Top-rated places in ${user.city} that deliver in 30 minutes` },
    part === 'night'
      ? { emoji: '🍨', text: 'Something sweet to finish the day' }
      : { emoji: '👥', text: `${meal[0].toUpperCase()}${meal.slice(1)} for two under ${rupees(budget)}` },
  ]
  if (user.allergens.length) list[3] = { emoji: '🛡️', text: `Something safe for my allergies under ${rupees(budget)}` }
  return list
}
