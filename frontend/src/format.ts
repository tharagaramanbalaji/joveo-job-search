// Shared formatting helpers and class strings (kept out of component files for fast refresh).
import type { Confidence, OutlookLabel, Run, SearchPlan } from './api'

export const inputClass =
  'w-full rounded-[3px] border border-rule bg-white px-3 py-2 text-[15px] text-ink placeholder:text-muted/70 transition-colors duration-150 hover:border-muted/60 focus:border-mark focus:outline-none focus:ring-2 focus:ring-mark/20'

export function money(value: number | null | undefined, currency: string): string {
  if (value == null) return 'n/a'
  if (currency === 'INR') {
    const lakh = value / 1e5
    if (lakh >= 100) return `₹${+(lakh / 100).toFixed(2)} crore`
    return `₹${+lakh.toFixed(2)} lakh`
  }
  return new Intl.NumberFormat('en-US', { style: 'currency', currency, maximumFractionDigits: 0 }).format(value)
}

export const pct = (v: number | null | undefined) => (v == null ? 'n/a' : `${Math.round(v * 100)}%`)

export function placeOf(plan: SearchPlan): string {
  return plan.location_scope === 'region' ? (plan.region ?? plan.city) : plan.city
}

export const CONFIDENCE_STEPS: Record<Confidence, number> = { Low: 1, Medium: 2, High: 3 }

export const OUTLOOK_TEXT: Record<OutlookLabel, string> = {
  Favourable: 'text-favourable',
  Competitive: 'text-competitive',
  'Hard to fill': 'text-hard',
}

/** Brief sections, in page order: the rail links to these ids. */
export const BRIEF_SECTIONS = [
  { id: 'summary', label: 'Summary' },
  { id: 'findings', label: 'Findings' },
  { id: 'recommendations', label: 'Recommendations' },
  { id: 'outlook', label: 'Hiring outlook' },
  { id: 'method', label: 'How it was researched' },
  { id: 'sources', label: 'Sources' },
]

export const isWorking = (r: Run) => r.busy || r.status === 'running' || r.status === 'retrying_search'
