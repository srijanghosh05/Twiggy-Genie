import { describe, expect, it } from 'vitest'
import { daypart, greeting, starters } from './starters'

const base = { diet: 'veg' as const, default_budget: 500, city: 'Pune', allergens: [] }
const MEAT = /chicken|mutton|fish|egg|prawn/i

describe('starters', () => {
  it('picks the part of the day', () => {
    expect([4, 5, 11, 12, 16, 17, 21, 22].map(daypart))
      .toEqual(['night', 'morning', 'morning', 'afternoon', 'afternoon', 'evening', 'evening', 'night'])
    expect(greeting(9, 'Asha Rao')).toBe('Good morning, Asha')
    expect(greeting(23, '')).toBe('Up late, there')
  })

  it('gives four suggestions using the budget and city', () => {
    const s = starters(13, base)
    expect(s).toHaveLength(4)
    expect(s.map((x) => x.text).join(' | ')).toMatch(/₹250.*Pune.*₹500/)
    expect(starters(13, { ...base, default_budget: 1500 }).map((x) => x.text).join(' | ')).toMatch(/₹750.*₹1,500/)
  })

  it('never suggests meat or egg to veg and Jain users', () => {
    for (const diet of ['veg', 'jain'] as const) {
      for (let h = 0; h < 24; h++) {
        for (const s of starters(h, { ...base, diet })) expect(s.text).not.toMatch(MEAT)
      }
    }
  })

  it('suggests meat to non-veg users and mentions allergies when set', () => {
    expect(starters(13, { ...base, diet: 'nonveg' }).some((s) => MEAT.test(s.text))).toBe(true)
    expect(starters(13, { ...base, allergens: ['peanut'] }).some((s) => /allerg/i.test(s.text))).toBe(true)
  })
})
