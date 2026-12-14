import { useState, type ReactNode } from 'react'
import type { MarketBrief } from './api'
import { OUTLOOK_TEXT, money, pct, placeOf } from './format'
import { AlertIcon, ConfidenceMeter, ExternalIcon, Sheet, SheetHeading } from './ui'

const DIMENSION: Record<string, string> = { demand: 'Demand', compensation: 'Pay', skills: 'Skills', outlook: 'Outlook' }
const MAX_MARKS = 6

export function BriefView({ brief }: { brief: MarketBrief }) {
  // Footnote numbers follow the order of the Sources list.
  const sourceNo = new Map(brief.evidence.map((e, i) => [e.posting_id, i + 1]))
  const payIds = new Set(brief.compensation.disclosed.posting_ids)
  const [flash, setFlash] = useState<{ n: number; tick: number } | null>(null)

  function jump(n: number) {
    setFlash((f) => ({ n, tick: (f?.tick ?? 0) + 1 }))
    document.getElementById(`source-${n}`)?.scrollIntoView({ block: 'center' })
  }

  const marks = (ids: string[]) => {
    const nums = [...new Set(ids.map((id) => sourceNo.get(id)).filter((n): n is number => n != null))].sort((a, b) => a - b)
    return nums.length ? <Marks nums={nums} onJump={jump} /> : null
  }

  return (
    <Sheet>
      <NoteHeader brief={brief} />

      <Part id="findings">
        <SheetHeading aside={<span className="text-[13px] text-muted">Blue numbers link to their sources</span>}>Findings</SheetHeading>
        <ol>
          {brief.insights.map((ins) => (
            <li
              key={ins.fact_id}
              className="grid gap-x-6 gap-y-2 border-b border-rule-soft px-7 py-4 last:border-b-0 sm:grid-cols-[5rem_1fr_8.5rem]"
            >
              <span className="pt-1 text-[13px] font-semibold text-muted">{DIMENSION[ins.dimension] ?? ins.dimension}</span>
              <div>
                <p className="max-w-[72ch] font-serif text-[16.5px] leading-relaxed text-ink">
                  {ins.finding}
                  {marks(ins.evidence)}
                </p>
                {ins.caveat && <p className="mt-1 text-[13.5px] text-muted italic">{ins.caveat}</p>}
              </div>
              <div className="flex flex-row items-center gap-3 pt-1 sm:flex-col sm:items-end sm:gap-1">
                <ConfidenceMeter level={ins.confidence} />
                <span className="text-[13px] text-muted">
                  {ins.supporting_postings} {ins.supporting_postings === 1 ? 'posting' : 'postings'}
                </span>
              </div>
            </li>
          ))}
        </ol>
      </Part>

      <Recommendations brief={brief} />
      <OutlookSignals brief={brief} />
      <Skills brief={brief} />
      <DemandPay brief={brief} />

      <Method brief={brief} />

      <Part id="sources">
        <SheetHeading aside={<span className="text-[13px] text-muted">{brief.evidence.length} postings cited</span>}>Sources</SheetHeading>
        <ol className="grid gap-x-8 px-6 py-2 md:grid-cols-2">
          {brief.evidence.map((e, i) => {
            const n = i + 1
            return (
              <li
                key={`${e.posting_id}-${flash?.n === n ? flash.tick : 0}`}
                id={`source-${n}`}
                className={`grid grid-cols-[1.75rem_1fr] gap-2 rounded-[3px] border-b border-rule-soft px-1 py-2.5 text-[14px] ${
                  flash?.n === n ? 'source-flash' : ''
                }`}
              >
                <span className="text-right font-semibold text-mark">{n}</span>
                <span className="min-w-0">
                  {e.url ? (
                    <a href={e.url} target="_blank" rel="noreferrer" className="font-semibold text-ink hover:text-mark hover:underline">
                      {e.title} <ExternalIcon />
                      <span className="sr-only"> (opens in a new tab)</span>
                    </a>
                  ) : (
                    <span className="font-semibold text-ink">{e.title}</span>
                  )}
                  <span className="block text-[13px] text-muted">
                    {e.company ?? 'Employer not named'}
                    {payIds.has(e.posting_id) && ' · states pay'}
                  </span>
                </span>
              </li>
            )
          })}
        </ol>
        <p className="border-t border-rule-soft px-7 py-4 text-[13px] text-muted">
          <a href="https://www.adzuna.in" target="_blank" rel="noreferrer" className="font-semibold text-ink hover:underline">
            Jobs data by Adzuna
          </a>
          . Every figure in this brief is computed from these postings;{' '}
          {brief.narrative_source === 'llm'
            ? 'the wording was written by the model and checked against the figures.'
            : brief.narrative_source === 'mixed'
              ? 'some model wording failed the figure check and was replaced with template text.'
              : 'the wording is template text.'}
        </p>
      </Part>
    </Sheet>
  )
}

/** One section of the note: divided from the previous one by a rule. */
function Part({ id, className = '', children }: { id?: string; className?: string; children: ReactNode }) {
  return (
    <section id={id} className={`scroll-mt-4 border-t border-rule first:border-t-0 ${className}`}>
      {children}
    </section>
  )
}

function NoteHeader({ brief }: { brief: MarketBrief }) {
  const band = brief.recommendations.salary_band
  const label = brief.hiring_outlook.label
  const date = new Date(brief.generated_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
  const d = brief.demand
  return (
    <Part id="summary" className="grid lg:grid-cols-[1fr_19rem]">
      <div className="px-7 pt-7 pb-7 lg:pr-10">
        <h1 className="font-serif text-[36px] leading-[1.1] font-semibold text-ink">
          {brief.plan.role} in {placeOf(brief.plan)}
        </h1>
        <p className="mt-2 text-[14px] text-muted">
          Market note · {date} · {d.relevant_postings} relevant postings from {d.unique_employers} employers
        </p>
        <p className="mt-5 max-w-[66ch] font-serif text-[18px] leading-relaxed text-body">{brief.summary}</p>
      </div>
      <aside
        aria-label="Hiring outlook"
        className="border-t border-rule bg-[#fafbfc] px-7 py-6 lg:rounded-tr-[4px] lg:border-t-0 lg:border-l"
      >
        <p className="text-[13px] font-semibold text-muted">Hiring outlook</p>
        <p className={`mt-1 font-serif text-[34px] leading-tight font-semibold ${OUTLOOK_TEXT[label]}`}>{label}</p>
        <p className="mt-2 text-[13.5px] leading-snug text-body">{brief.hiring_outlook.reason}</p>
        <dl className="mt-5 grid grid-cols-[1fr_auto] gap-x-4 gap-y-2.5 border-t border-rule pt-4 text-[14px]">
          <dt className="text-muted">Confidence</dt>
          <dd className="text-right">
            <ConfidenceMeter level={brief.hiring_outlook.confidence} />
          </dd>
          <dt className="text-muted">Score</dt>
          <dd className="text-right font-semibold">{brief.outlook_decision.score}</dd>
          <dt className="text-muted">Salary band</dt>
          <dd className="text-right font-semibold">
            {band.low == null ? 'Not enough data' : `${money(band.low, band.currency)} to ${money(band.high, band.currency)}`}
          </dd>
          <dt className="text-muted">State pay</dt>
          <dd className="text-right font-semibold">
            {brief.compensation.disclosed_any} of {brief.compensation.total_postings}
          </dd>
        </dl>
      </aside>
    </Part>
  )
}

function Recommendations({ brief }: { brief: MarketBrief }) {
  const rec = brief.recommendations
  const band = rec.salary_band
  const pay = brief.compensation.disclosed
  return (
    <Part id="recommendations">
      <SheetHeading>Recommendations</SheetHeading>
      <dl className="px-7 pb-2 text-[15px]">
        <Row term="Job title">
          <span className="font-semibold text-ink">{rec.job_title}</span>
        </Row>
        <Row term="Salary band">
          {band.low == null ? (
            <span className="text-muted">Too few postings state pay to suggest a band.</span>
          ) : (
            <>
              <span className="font-semibold text-ink">
                {money(band.low, band.currency)} to {money(band.high, band.currency)} a {band.period}
              </span>
              <BandBar low={band.low} high={band.high ?? band.low} min={pay.min} max={pay.max} median={pay.median} currency={band.currency} />
              <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
                {band.basis}
                <ConfidenceMeter level={band.confidence} />
              </span>
            </>
          )}
        </Row>
        <Row term="Lead with">
          {rec.lead_skills.length ? (
            <span className="flex flex-wrap gap-1.5">
              {rec.lead_skills.map((s) => (
                <span key={s} className="rounded-[2px] bg-ground px-2 py-0.5 text-[14px] text-ink">
                  {s}
                </span>
              ))}
            </span>
          ) : (
            <span className="text-muted">Not enough skill evidence.</span>
          )}
        </Row>
      </dl>
      {rec.notes.length > 0 && (
        <ul className="list-disc space-y-1.5 border-t border-rule-soft py-4 pr-7 pl-12 font-serif text-[15.5px] leading-relaxed text-body marker:text-rule">
          {rec.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
    </Part>
  )
}

/** The suggested band drawn on the full range of disclosed pay, with the median marked. */
function BandBar(p: { low: number; high: number; min: number | null; max: number | null; median: number | null; currency: string }) {
  const lo = Math.min(p.min ?? p.low, p.low)
  const hi = Math.max(p.max ?? p.high, p.high)
  if (hi <= lo) return null
  const at = (v: number) => ((v - lo) / (hi - lo)) * 100
  return (
    <span className="mt-3 block max-w-md" aria-hidden>
      <span className="relative block h-2 rounded-[1px] bg-rule-soft">
        <span className="absolute inset-y-0 rounded-[1px] bg-ink" style={{ left: `${at(p.low)}%`, width: `${Math.max(1, at(p.high) - at(p.low))}%` }} />
        {p.median != null && <span className="absolute -top-1 h-4 w-[2px] bg-mark" style={{ left: `${at(p.median)}%` }} />}
      </span>
      <span className="mt-1.5 flex justify-between gap-3 text-[12px] text-muted">
        <span>{money(lo, p.currency)}</span>
        {p.median != null && <span className="text-mark">median {money(p.median, p.currency)}</span>}
        <span>{money(hi, p.currency)}</span>
      </span>
    </span>
  )
}

function OutlookSignals({ brief }: { brief: MarketBrief }) {
  const o = brief.outlook_decision
  return (
    <Part id="outlook">
      <SheetHeading aside={<ConfidenceMeter level={o.confidence.level} />}>How the outlook was scored</SheetHeading>
      <table className="w-full text-left text-[14px]">
        <thead className="text-[13px] text-muted">
          <tr>
            <th className="py-2 pr-3 pl-7 font-medium">Signal</th>
            <th className="py-2 pr-3 font-medium">Reading</th>
            <th className="py-2 pr-7 text-right font-medium">Points</th>
          </tr>
        </thead>
        <tbody>
          {o.signals.map((s) => (
            <tr key={s.name} className="border-t border-rule-soft align-top">
              <td className="py-2.5 pr-3 pl-7 font-semibold text-ink">{s.name}</td>
              <td className="py-2.5 pr-3 text-body">
                {s.value}
                {s.note && <span className="block text-[12.5px] text-muted">{s.note}</span>}
              </td>
              <td className="py-2.5 pr-7 text-right font-semibold text-ink">{s.points > 0 ? `+${s.points}` : s.points}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="border-t border-rule-soft px-7 py-4 text-[13px] leading-relaxed text-muted">
        Total {o.score}. Zero or less is Favourable, 1 to 3 Competitive, 4 or more Hard to fill. Postings measure employer
        demand, not how many candidates exist.
      </p>
    </Part>
  )
}

function Skills({ brief }: { brief: MarketBrief }) {
  const s = brief.skills
  const top = s.top_skills.slice(0, 8)
  return (
    <Part>
      <SheetHeading aside={<ConfidenceMeter level={s.confidence.level} />}>Skills asked for</SheetHeading>
      <div className="px-7 py-4">
        {top.length === 0 ? (
          <p className="text-[14px] text-muted">No skills could be read from the posting snippets.</p>
        ) : (
          <table className="w-full max-w-[40rem] table-fixed text-[14px]">
            <caption className="sr-only">Postings naming each skill</caption>
            <tbody>
              {top.map((k) => (
                <tr key={k.skill}>
                  <th scope="row" className="w-36 truncate py-1.5 pr-3 text-left font-normal text-ink" title={k.skill}>
                    {k.skill}
                  </th>
                  <td className="py-1.5">
                    <span className="block h-1.5 rounded-[1px] bg-rule-soft">
                      <span className="block h-1.5 rounded-[1px] bg-mark" style={{ width: `${Math.max(3, k.share * 100)}%` }} />
                    </span>
                  </td>
                  <td className="w-20 py-1.5 pl-3 text-right text-muted">
                    {k.postings} <span className="text-[12px]">({pct(k.share)})</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {s.top_domain_knowledge.length > 0 && (
          <p className="mt-3 text-[13.5px] text-body">
            <span className="font-semibold">Also asked for: </span>
            {s.top_domain_knowledge.map((k) => k.skill).join(', ')}
          </p>
        )}
      </div>
      <p className="border-t border-rule-soft px-7 py-3 text-[13px] text-muted">
        {s.postings_with_skills} of {s.postings_analysed} postings named a skill. Postings arrive as short snippets, so these
        counts are lower bounds.
      </p>
    </Part>
  )
}

function DemandPay({ brief }: { brief: MarketBrief }) {
  const d = brief.demand
  const c = brief.compensation
  return (
    <Part>
      <SheetHeading aside={<ConfidenceMeter level={d.confidence.level} />}>Demand and pay</SheetHeading>
      <dl className="px-7 pb-2 text-[14px]">
        <Row term="Relevant">
          {d.relevant_postings} postings
          {d.api_reported_total != null && (
            <span className="block text-[13px] text-muted">
              The jobs API listed {d.api_reported_total} title matches over {d.api_total_window_days ?? d.window_days} days
            </span>
          )}
        </Row>
        <Row term="Employers">
          {d.unique_employers}, top five hold {pct(d.top_employer_share)}
          <span className="block text-[13px] text-muted">{d.top_employers.slice(0, 5).map((e) => e.company).join(', ')}</span>
        </Row>
        <Row term="Freshness">
          {d.postings_last_7_days} posted in the last 7 days
          {d.median_age_days != null && <span className="block text-[13px] text-muted">Median age {d.median_age_days} days</span>}
        </Row>
        <Row term="Pay stated">
          {c.disclosed.count} usable salaries, {pct(c.disclosure_rate)} of postings state pay
          {c.disclosed.median != null && (
            <span className="block text-[13px] text-muted">
              Median {money(c.disclosed.median, c.currency)}, range {money(c.disclosed.min, c.currency)} to{' '}
              {money(c.disclosed.max, c.currency)}
            </span>
          )}
        </Row>
      </dl>
    </Part>
  )
}

function Method({ brief }: { brief: MarketBrief }) {
  const n = brief.run_notes
  return (
    <Part id="method">
      <SheetHeading>How it was researched</SheetHeading>
      <div className="grid gap-x-10 gap-y-6 px-7 py-5 text-[14px] leading-relaxed md:grid-cols-2">
        <div className="space-y-5">
          {n.clarifications.map((c) => (
            <Block key={c.round} title={`Your answers, round ${c.round}`}>
              {c.questions.map((q) => (
                <p key={q.id} className="text-body">
                  {q.question} <span className="font-semibold text-ink">{c.answers[q.id] ?? 'No answer'}</span>
                </p>
              ))}
            </Block>
          ))}
          <Block title="Search">
            <p className="text-body">
              Plan: {n.plan_review ?? 'not recorded'}. {n.postings_retrieved} postings retrieved, {n.postings_analysed} analysed,
              search widened {n.retries_used} {n.retries_used === 1 ? 'time' : 'times'}.
            </p>
            <ul className="mt-2 space-y-1 text-[13px] text-muted">
              {n.search_history.map((a) => (
                <li key={a.round}>
                  Round {a.round + 1} ({a.max_days_old} days): {a.tool_calls.map((c) => c.query).join(', ')}; {a.new_unique_postings} new
                </li>
              ))}
            </ul>
          </Block>
          {n.assumptions.length > 0 && <Bullets title="Assumptions" items={n.assumptions} />}
        </div>
        <div className="space-y-5">
          <Bullets title="Limits of this data" items={n.limitations} />
          {n.errors.length > 0 && (
            <Block title="Problems during the run">
              <ul className="space-y-1.5 text-body">
                {n.errors.map((e) => (
                  <li key={e} className="flex gap-2">
                    <span className="text-muted">
                      <AlertIcon />
                    </span>
                    {e}
                  </li>
                ))}
              </ul>
            </Block>
          )}
        </div>
      </div>
    </Part>
  )
}

function Row({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 border-b border-rule-soft py-3 last:border-b-0 sm:grid-cols-[7.5rem_1fr] sm:gap-4">
      <dt className="font-semibold text-muted">{term}</dt>
      <dd className="min-w-0 text-ink">{children}</dd>
    </div>
  )
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1.5 text-[13px] font-semibold text-muted">{title}</h3>
      {children}
    </div>
  )
}

function Bullets({ title, items }: { title: string; items: string[] }) {
  return (
    <Block title={title}>
      <ul className="list-disc space-y-1 pl-5 text-body marker:text-rule">
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </Block>
  )
}

/** Footnote marks for one finding. Overflow expands in place so every cited source stays reachable. */
function Marks({ nums, onJump }: { nums: number[]; onJump: (n: number) => void }) {
  const [open, setOpen] = useState(false)
  const shown = open ? nums : nums.slice(0, MAX_MARKS)
  return (
    <span className="ml-1 font-sans text-[12px] font-semibold">
      {shown.map((n, i) => (
        <span key={n}>
          {i > 0 && <span className="align-super text-muted">,</span>}
          <a
            href={`#source-${n}`}
            onClick={(e) => {
              e.preventDefault()
              onJump(n)
            }}
            aria-label={`Source ${n}`}
            className="rounded-[2px] px-[2px] align-super text-mark no-underline hover:bg-mark-wash hover:underline"
          >
            {n}
          </a>
        </span>
      ))}
      {!open && nums.length > MAX_MARKS && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label={`Show ${nums.length - MAX_MARKS} more sources`}
          className="ml-1 rounded-[2px] px-[2px] align-super text-mark hover:bg-mark-wash hover:underline"
        >
          +{nums.length - MAX_MARKS} more
        </button>
      )}
    </span>
  )
}
