export type ButtonVariant = 'primary' | 'outline' | 'danger'

const styles: Record<ButtonVariant, string> = {
  primary: 'bg-turmeric text-[#231a00] font-semibold hover:bg-[#ffc63a] active:bg-[#e5a80f]',
  outline: 'border border-line text-fg hover:bg-sunken',
  danger: 'border border-danger/40 text-danger hover:bg-danger/10',
}

/** Shared by <Button> and by links that look like buttons. */
export const buttonClass = (variant: ButtonVariant = 'primary') =>
  'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg px-4 py-2 text-base leading-tight transition active:scale-[0.97] ' +
  `disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100 ${styles[variant]}`
