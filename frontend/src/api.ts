// Typed client for the backend run routes (backend/app/api/runs.py).

export type Confidence = 'High' | 'Medium' | 'Low'
export type OutlookLabel = 'Favourable' | 'Competitive' | 'Hard to fill'
export type RunStatus =
  | 'running'
  | 'awaiting_clarification'
  | 'awaiting_plan_approval'
  | 'retrying_search'
  | 'completed'
  | 'insufficient_data'
  | 'cancelled'
  | 'failed'

export type HiringRequest = {
  raw_text?: string
  role?: string
  location?: string
  seniority?: string
  work_arrangement?: string
  number_of_hires?: number
  currency?: string
  additional_context?: string
}

export type ClarificationQuestion = { id: string; field: string; question: string; options: string[] }

export type SearchPlan = {
  role: string
  title_variants: string[]
  city: string
  location_scope: 'city' | 'region'
  region: string | null
  country_code: string
  max_days_old: number
  target_postings: number
  min_relevant_postings: number
  max_retries: number
  exclude_terms: string[]
  currency: string
  assumptions: string[]
  strategy: string
}

export type ClarificationPause = {
  type: 'clarification'
  round: number
  max_rounds: number
  reasons: string[]
  questions: ClarificationQuestion[]
}
export type PlanPause = { type: 'plan_approval'; plan: SearchPlan; revision: number }

export type ToolCall = {
  query: string
  page: number
  max_days_old: number
  source: string
  provider: string | null
  cached: boolean
  returned: number
  total_available: number | null
  error: string | null
}
export type SearchAttempt = {
  round: number
  max_days_old: number
  broadening: string[]
  tool_calls: ToolCall[]
  new_unique_postings: number
  relevant_after_round: number
}

export type ConfidenceAssessment = { level: Confidence; supporting_postings: number; rationale: string }
export type SalaryStats = {
  count: number
  median: number | null
  p25: number | null
  p75: number | null
  min: number | null
  max: number | null
  posting_ids: string[]
}
export type SkillStat = { skill: string; kind: string; postings: number; share: number; variants_seen: string[] }

export type MarketBrief = {
  generated_at: string
  thread_id: string
  plan: SearchPlan
  summary: string
  insights: {
    fact_id: string
    dimension: string
    finding: string
    confidence: Confidence
    supporting_postings: number
    evidence: string[]
    caveat: string | null
  }[]
  recommendations: {
    job_title: string
    salary_band: {
      currency: string
      period: string
      low: number | null
      high: number | null
      basis: string
      confidence: Confidence
    }
    lead_skills: string[]
    notes: string[]
  }
  hiring_outlook: { label: OutlookLabel; reason: string; confidence: Confidence }
  demand: {
    relevant_postings: number
    unique_employers: number
    api_reported_total: number | null
    api_total_window_days: number | null
    window_days: number
    top_employers: { company: string; postings: number; share: number }[]
    top_employer_share: number | null
    postings_last_7_days: number
    median_age_days: number | null
    seniority_distribution: Record<string, number>
    confidence: ConfidenceAssessment
  }
  compensation: {
    currency: string
    total_postings: number
    disclosed_any: number
    disclosed: SalaryStats
    predicted: SalaryStats
    disclosure_rate: number
    excluded_count: number
    exclusion_notes: string[]
    confidence: ConfidenceAssessment
  }
  skills: {
    postings_analysed: number
    postings_with_skills: number
    top_skills: SkillStat[]
    top_domain_knowledge: SkillStat[]
    confidence: ConfidenceAssessment
  }
  outlook_decision: {
    label: OutlookLabel
    score: number
    signals: { name: string; value: string; points: number; note: string }[]
    confidence: ConfidenceAssessment
  }
  run_notes: {
    clarifications: { round: number; questions: ClarificationQuestion[]; answers: Record<string, string> }[]
    plan_review: string | null
    search_history: SearchAttempt[]
    postings_retrieved: number
    postings_analysed: number
    retries_used: number
    sample_sufficient: boolean
    assumptions: string[]
    limitations: string[]
    errors: string[]
  }
  evidence: { posting_id: string; title: string; company: string | null; url: string | null }[]
  narrative_source: string
  data_source: string
}

export type RunValues = {
  request?: HiringRequest
  plan?: SearchPlan
  brief?: MarketBrief
  brief_markdown?: string
  search_attempts: SearchAttempt[]
  postings_collected: number
  relevant_postings: number
  skills_extracted_for: number
  skill_failures: number
  search_round?: number
  clarification_round?: number
  plan_review_note?: string | null
}

export type Run = {
  thread_id: string
  status: RunStatus
  stage: string | null
  pending: ClarificationPause | PlanPause | null
  errors: string[]
  values: RunValues
  busy: boolean
}

export type PlanReview = { approved: boolean; edited_plan?: SearchPlan; feedback?: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* not JSON */
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () =>
    call<{ status: string; missing_credentials: string[]; jobs_providers: string[]; jobs_country: string }>(
      '/api/health',
    ),
  start: (req: HiringRequest) => call<Run>('/api/runs', { method: 'POST', body: JSON.stringify(req) }),
  get: (id: string) => call<Run>(`/api/runs/${id}`),
  answer: (id: string, answers: Record<string, string>) =>
    call<Run>(`/api/runs/${id}/clarification`, { method: 'POST', body: JSON.stringify({ answers }) }),
  review: (id: string, review: PlanReview) =>
    call<Run>(`/api/runs/${id}/plan`, { method: 'POST', body: JSON.stringify(review) }),
  briefUrl: (id: string, format: 'md' | 'json') => `/api/runs/${id}/brief.${format}`,
}
