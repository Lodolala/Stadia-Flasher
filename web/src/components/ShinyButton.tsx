import type { ReactNode } from 'react'
import { cn } from '../lib/utils'

type Variant = 'primary' | 'ghost' | 'danger'

type Props = {
  children: ReactNode
  onClick?: () => void
  disabled?: boolean
  loading?: boolean
  variant?: Variant
  size?: 'md' | 'lg'
  className?: string
}

const base =
  'group relative inline-flex select-none items-center justify-center gap-2 overflow-hidden ' +
  'rounded-xl font-medium tracking-tight transition-all duration-200 ' +
  'disabled:cursor-not-allowed disabled:opacity-40 focus-visible:outline-none ' +
  'focus-visible:ring-2 focus-visible:ring-stadia-blue/60 focus-visible:ring-offset-2 ' +
  'focus-visible:ring-offset-ink-950'

const variants: Record<Variant, string> = {
  primary:
    'bg-gradient-to-b from-white to-mist-200 text-ink-950 shadow-[0_1px_0_0_rgba(255,255,255,.6)_inset,0_10px_30px_-12px_rgba(255,255,255,.35)] ' +
    'hover:from-white hover:to-white hover:shadow-[0_1px_0_0_rgba(255,255,255,.8)_inset,0_14px_40px_-10px_rgba(255,255,255,.45)] ' +
    'active:translate-y-px',
  ghost:
    'border border-white/[.12] bg-white/[.04] text-mist-100 backdrop-blur-md ' +
    'hover:border-white/20 hover:bg-white/[.07] active:translate-y-px',
  danger:
    'border border-danger/30 bg-danger/10 text-danger hover:bg-danger/15 hover:border-danger/50',
}

const sizes = {
  md: 'h-10 px-4 text-[13.5px]',
  lg: 'h-12 px-6 text-[15px]',
}

export function ShinyButton({
  children,
  onClick,
  disabled,
  loading,
  variant = 'primary',
  size = 'md',
  className,
}: Props) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled || loading}
      className={cn(base, variants[variant], sizes[size], className)}
    >
      {/* sweep highlight on hover */}
      <span className="pointer-events-none absolute inset-0 -translate-x-full bg-gradient-to-r from-transparent via-white/25 to-transparent transition-transform duration-700 group-hover:translate-x-full" />
      {loading && (
        <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent opacity-70" />
      )}
      <span className="relative z-10 flex items-center gap-2">{children}</span>
    </button>
  )
}
