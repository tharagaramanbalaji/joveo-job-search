import type { Run } from './api'
import { isWorking } from './format'
import { CheckIcon, Sheet, Spinner } from './ui'

// Graph nodes grouped into the steps a recruiter cares about (see backend/app/graph/builder.py).
const STEPS: { label: string; doing: string; stages: string[] }[] = [
  { label: 'Understand the request', doing: 'Reading your request', stages: ['intake', 'interpret', 'clarify'] },
  { label: 'Plan the search', doing: 'Drafting a search plan', stages: ['plan', 'approve_plan'] },
  { label: 'Search job postings', doing: 'Searching job postings', stages: ['fetch_postings', 'process_postings', 'broaden_search'] },
  { label: 'Check relevance', doing: 'Checking each posting is relevant', stages: ['assess_relevance'] },
  { label: 'Extract skills', doing: 'Extracting skills from postings', stages: ['start_analysis', 'extract_skill_batch'] },
  { label: 'Analyse the market', doing: 'Analysing demand, pay and skills', stages: ['analyse'] },
  { label: 'Write the brief', doing: 'Writing the brief', stages: ['write_brief'] },
]


/** Which step is current, and whether the agent is working on it or waiting for the user. */
function position(run: Run): { active: number; waiting: boolean; working: boolean } {
  const idx = Math.max(0, STEPS.findIndex((s) => run.stage && s.stages.includes(run.stage)))
  const working = isWorking(run)
  const waiting = !run.busy && run.pending != null
  if (run.status === 'completed' && run.stage === 'write_brief') return { active: STEPS.length, waiting, working }
  // The checkpoint names the last finished node, so while working the next step is the live one.
  const advance = working && run.stage && run.stage !== 'intake' ? 1 : 0
  return { active: Math.min(idx + advance, STEPS.length - 1), waiting, working }
}

/** The run's steps, drawn in the navy rail. */
export function RunSteps({ run }: { run: Run }) {
  const { active, waiting, working } = position(run)
  return (
    <ol className="space-y-0.5" aria-label="Run progress">
      {STEPS.map((s, i) => {
        const state = i < active ? 'done' : i === active ? (waiting ? 'waiting' : working ? 'active' : 'stopped') : 'pending'
        const current = state === 'active' || state === 'waiting'
        return (
          <li
            key={s.label}
            aria-current={current ? 'step' : undefined}
            className={`flex items-center gap-3 rounded-[3px] px-2.5 py-1.5 text-[13.5px] ${
              current ? 'bg-ink-raised text-white' : state === 'done' || state === 'stopped' ? 'text-rail-text' : 'text-rail-muted'
            }`}
          >
            <span
              aria-hidden
              className={`grid size-[18px] shrink-0 place-items-center rounded-full text-[10.5px] font-bold ${
                state === 'done'
                  ? 'bg-rail-text text-ink'
                  : state === 'waiting'
                    ? 'bg-[#f3c96b] text-ink'
                    : state === 'active'
                      ? 'text-white'
                      : 'border border-ink-line text-rail-muted'
              }`}
            >
              {state === 'done' ? <CheckIcon /> : state === 'active' ? <Spinner /> : i + 1}
            </span>
            <span className="min-w-0 flex-1">{s.label}</span>
            {state === 'waiting' && <span className="text-[11.5px] font-semibold text-[#f3c96b]">Your turn</span>}
            {state === 'active' && <span className="sr-only">(in progress)</span>}
          </li>
        )
      })}
    </ol>
  )
}

/** Main-area sheet while the agent works between pauses. */
export function WorkingSheet({ run }: { run: Run }) {
  const v = run.values
  const { active } = position(run)
  const step = STEPS[Math.min(active, STEPS.length - 1)]
  const rounds = v.search_attempts ?? []
  const searching = active >= 2

  return (
    <Sheet>
      <div className="px-7 pt-7 pb-6">
        <h1 className="flex items-center gap-3 font-serif text-[30px] leading-tight font-semibold text-ink">
          <span className="text-mark">
            <Spinner />
          </span>
          {step.doing}
        </h1>
        <p className="mt-2 max-w-[62ch] text-[15px] leading-relaxed text-muted" aria-live="polite">
          {searching
            ? 'A full run takes a few minutes: each posting is checked for relevance and read for skills. You can leave this page; its address reopens the run.'
            : 'The agent pauses here if it needs to ask you something, and shows you its search plan before fetching anything.'}
        </p>
      </div>

      {searching && (
        <dl className="grid grid-cols-3 border-t border-rule-soft">
          <Count label="Postings found" value={v.postings_collected} />
          <Count label="Judged relevant" value={v.relevant_postings} />
          <Count label="Read for skills" value={v.skills_extracted_for} />
        </dl>
      )}

      {rounds.length > 0 && (
        <div className="border-t border-rule-soft px-7 py-5">
          <h2 className="text-[13px] font-semibold text-muted">Search rounds</h2>
          <table className="mt-2 w-full text-left text-[13.5px]">
            <thead className="text-muted">
              <tr>
                <th className="py-1.5 pr-4 font-medium">Round</th>
                <th className="py-1.5 pr-4 font-medium">Window</th>
                <th className="py-1.5 pr-4 font-medium">Titles searched</th>
                <th className="py-1.5 text-right font-medium">New postings</th>
              </tr>
            </thead>
            <tbody>
              {rounds.map((a) => (
                <tr key={a.round} className="border-t border-rule-soft align-top">
                  <td className="py-2 pr-4">{a.round + 1}</td>
                  <td className="py-2 pr-4 whitespace-nowrap">{a.max_days_old} days</td>
                  <td className="py-2 pr-4 text-body">
                    {a.tool_calls.map((c) => c.query).join(', ')}
                    {a.broadening.length > 0 && <span className="block text-[12.5px] text-muted">Broadened: {a.broadening.join('; ')}</span>}
                  </td>
                  <td className="py-2 text-right">{a.new_unique_postings}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Sheet>
  )
}

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col-reverse border-rule-soft px-7 py-4 not-first:border-l">
      <dt className="mt-1.5 text-[13px] text-muted">{label}</dt>
      <dd className="text-[26px] leading-none font-semibold text-ink">{value}</dd>
    </div>
  )
}
