import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type HiringRequest, type PlanReview, type Run } from './api'
import { BriefView } from './BriefView'
import { BRIEF_SECTIONS, isWorking, placeOf } from './format'
import { ClarificationForm, PlanReviewCard } from './Pauses'
import { RunSteps, WorkingSheet } from './Progress'
import { RequestForm } from './RequestForm'
import { Button, DownloadIcon, ErrorNote, Sheet } from './ui'

const POLL_MS = 2000

// The run id lives in the URL so a refresh (or a shared link) reopens the same run.
const readRunId = () => new URLSearchParams(window.location.search).get('run')
function writeRunId(id: string | null) {
  const url = new URL(window.location.href)
  if (id) url.searchParams.set('run', id)
  else url.searchParams.delete('run')
  window.history.replaceState(null, '', url)
}

export default function App() {
  const [run, setRun] = useState<Run | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [setupProblem, setSetupProblem] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    api
      .health()
      .then((h) => {
        if (h.status !== 'ok')
          setSetupProblem(`The agent is missing credentials (${h.missing_credentials.join(', ') || 'jobs source'}). Add them to .env and restart the backend.`)
      })
      .catch(() => setSetupProblem('The backend is not reachable. Start it on port 8000, then reload this page.'))
    const id = readRunId()
    if (id) {
      api
        .get(id)
        .then(setRun)
        .catch(() => writeRunId(null))
    }
  }, [])

  // Poll while the agent works; stop as soon as it pauses for the user or finishes.
  useEffect(() => {
    window.clearTimeout(timer.current)
    if (!run || !isWorking(run)) return
    timer.current = window.setTimeout(async () => {
      try {
        setRun(await api.get(run.thread_id))
      } catch (e) {
        setError(`Lost contact with the agent: ${(e as Error).message}. Retrying.`)
        setRun({ ...run })
      }
    }, POLL_MS)
    return () => window.clearTimeout(timer.current)
  }, [run])

  const act = useCallback(async (fn: () => Promise<Run>) => {
    setSending(true)
    setError(null)
    try {
      const next = await fn()
      setRun(next)
      writeRunId(next.thread_id)
      window.scrollTo({ top: 0 })
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSending(false)
    }
  }, [])

  const start = (req: HiringRequest) => act(() => api.start(req))
  const answer = (answers: Record<string, string>) => run && act(() => api.answer(run.thread_id, answers))
  const review = (r: PlanReview) => run && act(() => api.review(run.thread_id, r))
  const reset = () => {
    setRun(null)
    setError(null)
    writeRunId(null)
  }

  const pending = run && !run.busy ? run.pending : null
  const brief = run?.values.brief
  const ended = run && !isWorking(run) && !pending && !brief

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[17rem_1fr] lg:bg-[linear-gradient(to_right,var(--color-ink)_17rem,transparent_17rem)]">
      <Rail run={run} onReset={reset} />

      <main className="min-w-0 px-5 py-6 sm:px-8 lg:px-10 lg:py-9">
        <div className="mx-auto max-w-[68rem] space-y-6">
          {setupProblem && <ErrorNote>{setupProblem}</ErrorNote>}
          {error && <ErrorNote>{error}</ErrorNote>}

          {!run && <RequestForm onStart={start} busy={sending} />}
          {pending?.type === 'clarification' && (
            <ClarificationForm key={`c${pending.round}`} pause={pending} onAnswer={answer} sending={sending} />
          )}
          {pending?.type === 'plan_approval' && (
            <PlanReviewCard key={`p${pending.revision}`} pause={pending} onReview={review} sending={sending} />
          )}
          {run && !pending && isWorking(run) && <WorkingSheet run={run} />}
          {ended && <EndState run={run} onRestart={reset} />}
          {brief && <BriefView brief={brief} />}
        </div>
      </main>
    </div>
  )
}

function Rail({ run, onReset }: { run: Run | null; onReset: () => void }) {
  const brief = run?.values.brief
  const plan = run?.values.plan
  const request = run?.values.request
  const title = plan
    ? `${plan.role} · ${placeOf(plan)}`
    : request
      ? [request.role, request.location].filter(Boolean).join(' · ') || request.raw_text
      : null

  return (
    <aside className="bg-ink text-rail-text lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col">
      <div className="flex items-center justify-between gap-4 px-5 py-4 lg:block lg:px-5 lg:pt-6 lg:pb-5">
        <p className="text-[15px] font-bold tracking-[-0.005em] text-white">Talent Market Scout</p>
        <p className="hidden text-[12.5px] leading-snug text-rail-muted lg:mt-1 lg:block">Hiring market briefs from live job postings</p>
        {run && (
          <button
            onClick={onReset}
            className="min-h-9 rounded-[3px] border border-ink-line px-3 text-[13px] font-semibold text-white transition-colors duration-150 hover:bg-ink-raised lg:hidden"
          >
            New research
          </button>
        )}
      </div>

      {run && (
        <nav aria-label="This run" className="hidden flex-1 overflow-y-auto border-t border-ink-line px-3 py-5 lg:block">
          {title && <p className="mb-3 px-2.5 text-[13px] leading-snug font-semibold text-white">{title}</p>}
          <RunSteps run={run} />

          {brief && (
            <>
              <p className="mt-7 mb-1.5 px-2.5 text-[12.5px] font-semibold text-rail-muted">In this brief</p>
              <ul>
                {BRIEF_SECTIONS.map((s) => (
                  <li key={s.id}>
                    <a
                      href={`#${s.id}`}
                      className="block rounded-[3px] px-2.5 py-1.5 text-[13.5px] text-rail-text transition-colors duration-150 hover:bg-ink-raised hover:text-white"
                    >
                      {s.label}
                    </a>
                  </li>
                ))}
              </ul>
              <p className="mt-6 mb-1.5 px-2.5 text-[12.5px] font-semibold text-rail-muted">Download</p>
              <div className="flex gap-1 px-1">
                {(['md', 'json'] as const).map((f) => (
                  <a
                    key={f}
                    href={api.briefUrl(run.thread_id, f)}
                    className="inline-flex items-center gap-1.5 rounded-[3px] px-2 py-1.5 text-[13.5px] font-semibold text-white transition-colors duration-150 hover:bg-ink-raised"
                  >
                    <DownloadIcon />
                    {f === 'md' ? 'Markdown' : 'JSON'}
                  </a>
                ))}
              </div>
            </>
          )}
        </nav>
      )}

      {!run && (
        <div className="hidden border-t border-ink-line px-5 py-5 text-[13.5px] leading-relaxed lg:block">
          <p className="font-semibold text-white">How a run works</p>
          <ol className="mt-2 list-decimal space-y-1.5 pl-4 marker:text-rail-muted">
            <li>You name a role and a place.</li>
            <li>The agent asks if anything is unclear.</li>
            <li>You approve its search plan.</li>
            <li>It reads live postings and writes a brief with sources.</li>
          </ol>
        </div>
      )}

      {run && (
        <div className="hidden border-t border-ink-line p-4 lg:block">
          <button
            onClick={onReset}
            className="min-h-10 w-full rounded-[3px] border border-ink-line text-[13.5px] font-semibold text-white transition-colors duration-150 hover:bg-ink-raised"
          >
            New research
          </button>
        </div>
      )}

      {run && (
        <div className="border-t border-ink-line px-3 py-3 lg:hidden">
          {brief ? (
            <details className="group">
              <summary className="flex min-h-9 cursor-pointer list-none items-center justify-between rounded-[3px] px-2.5 text-[13.5px] text-rail-text hover:bg-ink-raised">
                All 7 steps done
                <span className="text-[12.5px] text-rail-muted group-open:hidden">Show</span>
                <span className="hidden text-[12.5px] text-rail-muted group-open:inline">Hide</span>
              </summary>
              <div className="mt-1">
                <RunSteps run={run} />
              </div>
            </details>
          ) : (
            <RunSteps run={run} />
          )}
          {brief && (
            <div className="mt-3 flex gap-1 border-t border-ink-line pt-3">
              {(['md', 'json'] as const).map((f) => (
                <a
                  key={f}
                  href={api.briefUrl(run.thread_id, f)}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-[3px] px-2.5 text-[13.5px] font-semibold text-white hover:bg-ink-raised"
                >
                  <DownloadIcon />
                  Download {f === 'md' ? 'Markdown' : 'JSON'}
                </a>
              ))}
            </div>
          )}
        </div>
      )}
    </aside>
  )
}

function EndState({ run, onRestart }: { run: Run; onRestart: () => void }) {
  const text: Record<string, { title: string; body: string }> = {
    cancelled: { title: 'Research cancelled', body: 'You cancelled at the plan stage, so no job postings were fetched.' },
    insufficient_data: {
      title: 'Not enough postings for a brief',
      body: 'Even after widening the search, too few relevant postings came back to write a reliable brief. Try a broader role or location.',
    },
    failed: { title: 'The run stopped', body: 'Something went wrong inside the agent. The details are below.' },
    completed: { title: 'Run finished without a brief', body: 'The agent finished but did not produce a brief.' },
  }
  const t = text[run.status] ?? { title: 'Run ended', body: `Status: ${run.status}` }
  return (
    <Sheet>
      <div className="px-7 py-7">
        <h1 className="font-serif text-[30px] leading-tight font-semibold text-ink">{t.title}</h1>
        <p className="mt-2 max-w-[62ch] text-[15px] text-muted">{t.body}</p>
        {run.errors.length > 0 && (
          <ul className="mt-4 list-disc space-y-1 pl-5 text-[14px] text-body marker:text-rule">
            {run.errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        )}
        <Button className="mt-6" onClick={onRestart}>
          Start new research
        </Button>
      </div>
    </Sheet>
  )
}
