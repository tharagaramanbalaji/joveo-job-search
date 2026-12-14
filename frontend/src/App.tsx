import { useEffect, useState } from 'react'

type Health = {
  status: 'ok' | 'degraded'
  missing_credentials: string[]
  reasoning_model: string
  extraction_model: string
  jobs_country: string
}

// Phase 1 placeholder: confirms the frontend can reach the backend.
// The real screens (intake, clarification, plan review, progress, report) arrive in Phase 7.
export default function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetch('/api/health')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setHealth)
      .catch((e: Error) => setError(e.message))
  }, [])

  return (
    <main className="mx-auto max-w-2xl p-8 font-sans text-slate-800">
      <h1 className="text-2xl font-semibold">Talent Market Scout</h1>
      <p className="mt-1 text-slate-500">Backend connection check</p>
      {error && <p className="mt-6 text-red-700">Backend unreachable: {error}</p>}
      {health && (
        <dl className="mt-6 grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
          <dt className="text-slate-500">Status</dt>
          <dd>{health.status}</dd>
          <dt className="text-slate-500">Missing credentials</dt>
          <dd>{health.missing_credentials.length ? health.missing_credentials.join(', ') : 'none'}</dd>
          <dt className="text-slate-500">Models</dt>
          <dd>{health.reasoning_model} / {health.extraction_model}</dd>
        </dl>
      )}
    </main>
  )
}
