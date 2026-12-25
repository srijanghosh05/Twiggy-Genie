export type Diet = 'veg' | 'jain' | 'eggetarian' | 'nonveg'
export type Allergen = 'dairy' | 'gluten' | 'soy' | 'peanut' | 'tree_nut' | 'egg' | 'shellfish'

export interface User {
  id: string
  email: string | null
  name: string
  city: string
  address: string
  diet: Diet
  allergens: Allergen[]
  default_budget: number
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: User
}

/** Editable profile fields, as sent to POST /auth/signup and PATCH /auth/me. */
export interface ProfileInput {
  name: string
  city: string
  address: string
  diet: Diet
  allergens: Allergen[]
  default_budget: number
}

export interface SignupInput extends ProfileInput {
  email: string
  password: string
}
