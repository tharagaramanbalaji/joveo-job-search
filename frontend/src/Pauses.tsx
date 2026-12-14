import { useState, type FormEvent, type ReactNode } from 'react'
import type { ClarificationPause, PlanPause, PlanReview, SearchPlan } from './api'
import { inputClass } from './format'
import { Button, Field, Sheet, Spinner, WaitingBand } from './ui'

export function ClarificationForm({
  pause,
  onAnswer,
  sending,
}: {
  pause: ClarificationPause
  onAnswer: (answers: Record<string, string>) => void
  sending: boolean
}) {
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const set = (id: string, v: string) => setAnswers((a) => ({ ...a, [id]: v }))
  const complete = pause.questions.every((q) => (answers[q.id] ?? '').trim())

  function submit(e: FormEvent) {
    e.preventDefault()
    onAnswer(Object.fromEntries(Object.entries(answers).map(([k, v]) => [k, v.trim()])))
  }

  return (
    <Sheet>
      <WaitingBand>
        The agent is waiting for your answer · question round {pause.round} of {pause.max_rounds}
      </WaitingBand>
      <div className="px-7 pt-6">
        <h1 className="font-serif text-[30px] leading-tight font-semibold text-ink">
          {pause.questions.length > 1 ? 'A few questions before searching' : 'One question before searching'}
        </h1>
        {pause.reasons.length > 0 && (
          <ul className="mt-3 list-disc space-y-1 pl-5 text-[15px] text-muted marker:text-rule">
            {pause.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        )}
      </div>
      <form onSubmit={submit} className="space-y-6 px-7 pt-6 pb-7">
        {pause.questions.map((q) => (
          <fieldset key={q.id}>
            <legend className="font-serif text-[18px] font-semibold text-ink">{q.question}</legend>
            {q.options.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Suggested answers">
                {q.options.map((opt) => {
                  const on = answers[q.id] === opt
                  return (
                    <button
                      type="button"
                      key={opt}
                      onClick={() => set(q.id, opt)}
                      aria-pressed={on}
                      className={`min-h-9 rounded-[3px] border px-3.5 text-sm font-semibold transition-colors duration-150 ${
                        on ? 'border-mark bg-mark text-white' : 'border-rule bg-white text-ink hover:border-mark/50 hover:bg-mark-wash'
                      }`}
                    >
                      {opt}
                    </button>
                  )
                })}
              </div>
            )}
            <input
              className={`${inputClass} mt-3`}
              value={answers[q.id] ?? ''}
              onChange={(e) => set(q.id, e.target.value)}
              placeholder={q.options.length ? 'Or write your own answer' : 'Your answer'}
              aria-label={q.question}
            />
          </fieldset>
        ))}
        <div className="border-t border-rule-soft pt-5">
          <Button type="submit" disabled={sending || !complete}>
            {sending && <Spinner />} Send answer and continue
          </Button>
        </div>
      </form>
    </Sheet>
  )
}

const splitList = (s: string) =>
  s
    .split(',')
    .map((x) => x.trim())
    .filter(Boolean)

export function PlanReviewCard({
  pause,
  onReview,
  sending,
}: {
  pause: PlanPause
  onReview: (r: PlanReview) => void
  sending: boolean
}) {
  const plan = pause.plan
  const [editing, setEditing] = useState(false)
  const [titles, setTitles] = useState(plan.title_variants.join(', '))
  const [excludes, setExcludes] = useState(plan.exclude_terms.join(', '))
  const [days, setDays] = useState(plan.max_days_old)
  const [feedback, setFeedback] = useState('')
  const where = plan.location_scope === 'region' ? `All of ${plan.city}` : plan.city

  function approve() {
    if (!editing) return onReview({ approved: true })
    const edited: SearchPlan = {
      ...plan,
      title_variants: splitList(titles).slice(0, 8),
      exclude_terms: splitList(excludes).slice(0, 10),
      max_days_old: Math.min(365, Math.max(1, days || plan.max_days_old)),
    }
    onReview({ approved: true, edited_plan: edited })
  }

  return (
    <Sheet>
      <WaitingBand>
        Nothing is fetched until you approve this plan{pause.revision > 0 ? ` · revision ${pause.revision}` : ''}
      </WaitingBand>
      <div className="px-7 pt-6">
        <h1 className="font-serif text-[30px] leading-tight font-semibold text-ink">
          Search plan: {plan.role} in {where}
        </h1>
        {plan.strategy && <p className="mt-3 max-w-[68ch] font-serif text-[16.5px] leading-relaxed text-body">{plan.strategy}</p>}
      </div>

      {editing ? (
        <div className="space-y-5 px-7 pt-6">
          <Field label="Job titles to search" hint="comma separated, up to 8">
            <input className={inputClass} value={titles} onChange={(e) => setTitles(e.target.value)} />
          </Field>
          <Field label="Leave out titles containing" hint="comma separated">
            <input className={inputClass} value={excludes} onChange={(e) => setExcludes(e.target.value)} />
          </Field>
          <Field label="Postings from the last" hint="days, 1 to 365">
            <input
              type="number"
              min={1}
              max={365}
              className={`${inputClass} w-32`}
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
            />
          </Field>
        </div>
      ) : (
        <dl className="mx-7 mt-6 grid grid-cols-1 border-t border-rule-soft text-[15px] sm:grid-cols-[11rem_1fr]">
          <PlanRow term="Titles searched">
            <span className="flex flex-wrap gap-1.5">
              {plan.title_variants.map((t) => (
                <span key={t} className="rounded-[2px] bg-ground px-2 py-0.5 text-[14px] text-ink">
                  {t}
                </span>
              ))}
            </span>
          </PlanRow>
          {plan.exclude_terms.length > 0 && <PlanRow term="Left out">{plan.exclude_terms.join(', ')}</PlanRow>}
          <PlanRow term="Where">
            {where}, {plan.country_code.toUpperCase()} · pay reported in {plan.currency}
          </PlanRow>
          <PlanRow term="How much">
            Postings from the last {plan.max_days_old} days, aiming for {plan.target_postings}. If fewer than{' '}
            {plan.min_relevant_postings} are relevant, the search widens up to {plan.max_retries} times.
          </PlanRow>
          {plan.assumptions.length > 0 && (
            <PlanRow term="Assumptions">
              <ul className="list-disc space-y-1 pl-5 marker:text-rule">
                {plan.assumptions.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </PlanRow>
          )}
        </dl>
      )}

      <div className="flex flex-wrap gap-3 px-7 pt-6">
        <Button onClick={approve} disabled={sending}>
          {sending && <Spinner />} {editing ? 'Approve edited plan' : 'Approve and search'}
        </Button>
        <Button variant="secondary" onClick={() => setEditing((e) => !e)} disabled={sending}>
          {editing ? 'Discard edits' : 'Edit plan'}
        </Button>
      </div>

      <div className="mx-7 mt-7 border-t border-rule-soft pt-5 pb-7">
        <Field label="Or ask for a different plan">
          <span className="flex flex-col gap-2 sm:flex-row">
            <input
              className={inputClass}
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="Focus on fintech and include Power BI developer titles"
            />
            <Button
              variant="secondary"
              className="shrink-0"
              disabled={sending || !feedback.trim()}
              onClick={() => onReview({ approved: false, feedback: feedback.trim() })}
            >
              Revise plan
            </Button>
          </span>
        </Field>
        <Button variant="quiet" className="mt-3 -ml-4" disabled={sending} onClick={() => onReview({ approved: false })}>
          Cancel this research
        </Button>
      </div>
    </Sheet>
  )
}

function PlanRow({ term, children }: { term: string; children: ReactNode }) {
  return (
    <>
      <dt className="pt-3 text-[14px] font-semibold text-muted sm:border-b sm:border-rule-soft sm:pb-3">{term}</dt>
      <dd className="border-b border-rule-soft pt-1 pb-3 text-body sm:pt-3">{children}</dd>
    </>
  )
}
