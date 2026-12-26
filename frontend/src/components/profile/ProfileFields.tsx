import { ALLERGENS, BUDGET_MAX, BUDGET_MIN, BUDGET_STEP, CITIES, DIETS, rupees } from '../../lib/profile'
import type { Allergen, ProfileInput } from '../../lib/types'
import { Field } from '../ui/Field'
import { inputClass } from '../ui/inputClass'

/** Name, city, address, diet, allergens and budget, shared by signup and the profile page. */
export function ProfileFields({ value, onChange, errors }: {
  value: ProfileInput
  onChange: (next: ProfileInput) => void
  errors: Record<string, string>
}) {
  const set = <K extends keyof ProfileInput>(key: K, v: ProfileInput[K]) => onChange({ ...value, [key]: v })
  const toggleAllergen = (a: Allergen) =>
    set('allergens', value.allergens.includes(a) ? value.allergens.filter((x) => x !== a) : [...value.allergens, a])

  return (
    <div className="flex flex-col gap-5">
      <Field label="Name" error={errors.name}>
        {(p) => <input {...p} className={inputClass} value={value.name} autoComplete="name"
          onChange={(e) => set('name', e.target.value)} />}
      </Field>

      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="City" error={errors.city}>
          {(p) => (
            <select {...p} className={inputClass} value={value.city} onChange={(e) => set('city', e.target.value)}>
              {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          )}
        </Field>
        <Field label="Address" error={errors.address} hint="Optional. We deliver to your city centre otherwise.">
          {(p) => <input {...p} className={inputClass} value={value.address} autoComplete="street-address"
            placeholder="Flat, street, area" onChange={(e) => set('address', e.target.value)} />}
        </Field>
      </div>

      <fieldset className="flex flex-col gap-1.5">
        <legend className="mb-1.5 font-medium">Diet</legend>
        <div role="radiogroup" aria-label="Diet" className="grid grid-cols-2 gap-1 rounded-lg bg-sunken p-1 sm:grid-cols-4">
          {DIETS.map((d) => {
            const active = value.diet === d.value
            return (
              <button key={d.value} type="button" role="radio" aria-checked={active}
                onClick={() => set('diet', d.value)}
                className={`min-h-10 rounded-md px-3 transition-colors ${active
                  ? 'bg-leaf font-semibold text-[#f2f7ea]'
                  : 'text-muted hover:text-fg'}`}>
                <span aria-hidden>{d.emoji}</span> {d.label}
              </button>
            )
          })}
        </div>
        {errors.diet && <p role="alert" className="text-sm text-danger">{errors.diet}</p>}
      </fieldset>

      <fieldset className="flex flex-col gap-1.5">
        <legend className="font-medium">Allergies</legend>
        <p className="mb-1 text-sm text-muted">Pick everything you can't eat. Genie won't add a dish that contains it.</p>
        <div className="flex flex-wrap gap-2">
          {ALLERGENS.map((a) => {
            const on = value.allergens.includes(a.value)
            return (
              <button key={a.value} type="button" aria-pressed={on} onClick={() => toggleAllergen(a.value)}
                className={`min-h-10 rounded-lg border px-3 transition-colors ${on
                  ? 'border-danger bg-danger/10 font-semibold text-danger'
                  : 'border-line bg-surface hover:border-muted'}`}>
                <span aria-hidden>{a.emoji}</span> {a.label}
              </button>
            )
          })}
        </div>
        {errors.allergens && <p role="alert" className="text-sm text-danger">{errors.allergens}</p>}
      </fieldset>

      <Field label="Default budget per order" error={errors.default_budget}>
        {(p) => (
          <div className="flex items-center gap-3">
            <input type="range" min={BUDGET_MIN} max={BUDGET_MAX} step={BUDGET_STEP}
              aria-label="Budget slider" className="min-w-0 flex-1 accent-(--accent)"
              value={Math.min(Math.max(value.default_budget || BUDGET_MIN, BUDGET_MIN), BUDGET_MAX)}
              onChange={(e) => set('default_budget', Number(e.target.value))} />
            <div className="relative w-28">
              <span aria-hidden className="pointer-events-none absolute inset-y-0 left-3 grid place-items-center text-muted">₹</span>
              <input {...p} type="number" min={1} inputMode="numeric" className={`${inputClass} pl-7`}
                value={Number.isFinite(value.default_budget) ? value.default_budget : ''}
                onChange={(e) => set('default_budget', e.target.value === '' ? NaN : Number(e.target.value))} />
            </div>
          </div>
        )}
      </Field>
      <p className="sr-only" aria-live="polite">Budget {rupees(value.default_budget || 0)}</p>
    </div>
  )
}
