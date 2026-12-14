import type { ButtonHTMLAttributes, ReactNode } from 'react'
import type { Confidence } from './api'
import { CONFIDENCE_STEPS } from './format'

/** A white note sheet on the grey ground: the one container the app uses. */
export function Sheet({ id, children, className = '' }: { id?: string; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={`rounded-[4px] border border-rule bg-white ${className}`}>
      {children}
    </section>
  )
}

export function SheetHeading({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-7 pt-8 pb-3">
      <h2 className="font-serif text-[22px] leading-tight font-semibold text-ink">{children}</h2>
      {aside}
    </header>
  )
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'quiet' }

export function Button({ variant = 'primary', className = '', ...props }: ButtonProps) {
  const styles = {
    primary: 'bg-mark text-white hover:bg-mark-strong active:bg-ink disabled:bg-rule disabled:text-muted',
    secondary: 'border border-rule bg-white text-ink hover:border-muted/60 hover:bg-ground active:bg-rule-soft disabled:text-muted/60',
    quiet: 'text-muted hover:text-ink hover:bg-ground active:bg-rule-soft disabled:text-muted/50',
  }[variant]
  return (
    <button
      {...props}
      className={`inline-flex min-h-10 items-center justify-center gap-2 rounded-[3px] px-4 text-sm font-semibold transition-colors duration-150 disabled:cursor-not-allowed ${styles} ${className}`}
    />
  )
}

/** Confidence as a three-step meter plus its word, so it reads without colour. */
export function ConfidenceMeter({ level, className = '' }: { level: Confidence; className?: string }) {
  const filled = CONFIDENCE_STEPS[level]
  return (
    <span className={`inline-flex items-center gap-2 text-[13px] text-muted ${className}`}>
      <span aria-hidden className="flex gap-[3px]">
        {[1, 2, 3].map((i) => (
          <span key={i} className={`h-[7px] w-3.5 rounded-[1px] ${i <= filled ? 'bg-ink' : 'bg-rule'}`} />
        ))}
      </span>
      <span>
        {level}
        <span className="sr-only"> confidence</span>
      </span>
    </span>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="text-sm font-semibold text-ink">{label}</span>
      {hint && <span className="ml-2 text-[13px] text-muted">{hint}</span>}
      <span className="mt-1.5 block">{children}</span>
    </label>
  )
}

export function Spinner() {
  return (
    <span
      aria-hidden
      className="inline-block size-4 animate-spin rounded-full border-2 border-current border-r-transparent motion-reduce:animate-none"
    />
  )
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="flex gap-3 rounded-[4px] border border-hard/30 bg-[#fcf0f2] px-4 py-3 text-sm text-hard">
      <AlertIcon />
      <span>{children}</span>
    </p>
  )
}

/** The agent has paused for a person: shown at the top of every pause sheet. */
export function WaitingBand({ children }: { children: ReactNode }) {
  return (
    <div className="flex items-center gap-3 rounded-t-[4px] border-b border-wait-line bg-wait-wash px-7 py-3 text-sm font-semibold text-wait">
      <PauseIcon />
      {children}
    </div>
  )
}

const iconProps = {
  width: 16,
  height: 16,
  viewBox: '0 0 16 16',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.6,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
}

export function CheckIcon() {
  return (
    <svg {...iconProps} width={12} height={12} viewBox="0 0 12 12" strokeWidth={2}>
      <path d="M2.5 6.2 5 8.6l4.5-5" />
    </svg>
  )
}

export function PauseIcon() {
  return (
    <svg {...iconProps}>
      <circle cx="8" cy="8" r="6.2" />
      <path d="M6.4 5.6v4.8M9.6 5.6v4.8" />
    </svg>
  )
}

export function AlertIcon() {
  return (
    <svg {...iconProps} className="mt-0.5 shrink-0">
      <path d="M8 2.2 14.2 13H1.8L8 2.2Z" />
      <path d="M8 6.4v3M8 11.2v.1" />
    </svg>
  )
}

export function DownloadIcon() {
  return (
    <svg {...iconProps}>
      <path d="M8 2.5v7.5M4.8 7 8 10.2 11.2 7M3 13.5h10" />
    </svg>
  )
}

export function ExternalIcon() {
  return (
    <svg {...iconProps} width={12} height={12} viewBox="0 0 12 12" className="inline-block align-[-1px]">
      <path d="M5 2.5H2.5v7h7V7M7 2.5h2.5V5M9.3 2.7 5.5 6.5" />
    </svg>
  )
}
