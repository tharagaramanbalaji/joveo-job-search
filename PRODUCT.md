# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Two audiences, weighted equally:
- **Recruiters and talent-acquisition teams** who need a quick, defensible read on a hiring market (demand, pay, skills, difficulty) before opening a role or advising a hiring manager. They may run several requests in a session and scan results fast.
- **Assessment interviewers at Joveo** watching a live run on a shared screen with a role and location they choose. They judge whether the agent's reasoning, pauses and evidence are clear and honest.

## Product Purpose
Talent Market Scout turns a hiring request ("Data Analyst in Bangalore", "engineers in Texas") into an evidence-backed market brief. It asks a clarifying question when the request is vague, proposes a search plan the user approves or edits, searches live job postings, and reports demand, compensation, skills and a hiring outlook. Success: every number in the brief traces to real postings, each finding carries a confidence level, and the user understands what the agent did and where the data is thin.

## Positioning
A human-in-the-loop agent, not a black-box report: it pauses for a person at two points (clarification and plan approval) and computes every figure in code from listed postings, with the LLM limited to wording.

## Operating Context
Used in a desktop browser. Run lengths are several minutes, so the user leaves a run open and returns; the run is addressed by a URL. Output is also exported as Markdown and JSON for sharing.

## Capabilities and Constraints
- Flow: request → optional clarification (up to 2 rounds) → plan approval (approve, edit, revise with feedback, or cancel) → search with up to 2 broadenings → relevance check → skill extraction → analysis → brief.
- Brief sections: summary, insights with confidence and posting counts, recommendations (title, salary band, lead skills), hiring outlook with scored signals, run notes, evidence links.
- Data: Adzuna (India/INR by default; Jooble backup for US). Descriptions are 500-character snippets; salary disclosure is often low.
- Outlook measures employer demand, not candidate supply.
- Backend: FastAPI + LangGraph; frontend: React + Vite + TypeScript + Tailwind v4.

## Brand Commitments
Own neutral identity under the name "Talent Market Scout". It must not imitate Joveo's (or any company's) branding. Adzuna's "Jobs data by Adzuna" attribution must appear wherever listings are shown (Adzuna terms).

## Evidence on Hand
Real runs only: Data Analyst, Bangalore (cached Adzuna data) and AI Intern, India (live). No testimonials, customer logos or benchmarks exist; do not invent any.

## Product Principles
1. Evidence before assertion: every figure shows where it came from and how sure we are.
2. The human stays in charge: pauses are unmistakable and nothing is fetched before approval.
3. Honest about thin data: small samples and caveats are surfaced, never padded.
4. Calm under waiting: long runs show clear, truthful progress.

## Accessibility & Inclusion
No specific standard mandated; aim for WCAG 2.2 AA (contrast, keyboard use, focus, reduced motion).
