import { useState, type FormEvent } from 'react'
import type { HiringRequest } from './api'
import { inputClass } from './format'
import { Button, Field, Sheet, Spinner } from './ui'

const EXAMPLES: { label: string; note: string; req: HiringRequest }[] = [
  { label: 'Data Analyst, Bangalore', note: 'clear request', req: { role: 'Data Analyst', location: 'Bangalore' } },
  { label: 'Find engineers in Texas', note: 'vague: the agent will ask', req: { raw_text: 'Find engineers in Texas' } },
]

export function RequestForm({ onStart, busy }: { onStart: (r: HiringRequest) => void; busy: boolean }) {
  const [role, setRole] = useState('')
  const [location, setLocation] = useState('')
  const [seniority, setSeniority] = useState('')
  const [context, setContext] = useState('')

  function submit(e: FormEvent) {
    e.preventDefault()
    const req: HiringRequest = {}
    if (role.trim()) req.role = role.trim()
    if (location.trim()) req.location = location.trim()
    if (seniority) req.seniority = seniority
    if (context.trim()) req.additional_context = context.trim()
    onStart(req)
  }

  return (
    <Sheet>
      <div className="px-7 pt-7 pb-2">
        <h1 className="font-serif text-[32px] leading-tight font-semibold text-ink">What are you hiring for?</h1>
        <p className="mt-2 max-w-[60ch] text-[15px] leading-relaxed text-muted">
          Name a role and a place. The agent asks if anything is unclear, shows you its search plan before it fetches
          anything, then writes a brief where every figure cites the postings behind it.
        </p>
      </div>
      <form onSubmit={submit} className="space-y-5 px-7 pt-5 pb-7">
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Role">
            <input className={inputClass} value={role} onChange={(e) => setRole(e.target.value)} placeholder="Data Analyst" autoFocus />
          </Field>
          <Field label="Location">
            <input className={inputClass} value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Bangalore" />
          </Field>
        </div>
        <div className="grid gap-5 sm:grid-cols-[14rem_1fr]">
          <Field label="Seniority" hint="optional">
            <select className={inputClass} value={seniority} onChange={(e) => setSeniority(e.target.value)}>
              <option value="">Any level</option>
              <option value="intern">Intern</option>
              <option value="entry">Entry</option>
              <option value="mid">Mid</option>
              <option value="senior">Senior</option>
              <option value="lead">Lead</option>
            </select>
          </Field>
          <Field label="Anything else" hint="optional">
            <input
              className={inputClass}
              value={context}
              onChange={(e) => setContext(e.target.value)}
              placeholder="Needs Power BI, hybrid, hiring 3 people"
            />
          </Field>
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-4 border-t border-rule-soft pt-5">
          <Button type="submit" disabled={busy || (!role.trim() && !location.trim())}>
            {busy && <Spinner />} Start research
          </Button>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
            <span className="text-muted">Or try</span>
            {EXAMPLES.map((ex) => (
              <button
                key={ex.label}
                type="button"
                disabled={busy}
                onClick={() => onStart(ex.req)}
                className="rounded-[2px] font-semibold text-mark underline decoration-mark/30 underline-offset-4 transition-colors duration-150 hover:decoration-mark disabled:text-muted"
              >
                {ex.label}
                <span className="font-normal text-muted"> ({ex.note})</span>
              </button>
            ))}
          </div>
        </div>
      </form>
    </Sheet>
  )
}
