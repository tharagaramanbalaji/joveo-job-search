# Demo walkthrough script (2–3 minutes)

Have open before recording: the GitHub repo, VS Code with `backend/app/graph/builder.py`, the web UI at http://localhost:5173 with a finished brief, and `samples/engineers-texas/run.json`.

| Time | Show | Say (roughly) |
|---|---|---|
| 0:00–0:15 | README top | "Talent Market Scout turns a hiring request into an evidence-backed market brief from live job postings. It's a LangGraph agent with two human-in-the-loop pauses." |
| 0:15–0:50 | README graph diagram, then `builder.py` | "The state is a typed `ScoutState`. Two conditional edges carry the assignment's decisions: after `interpret`, clarify or plan; after `assess_relevance`, analyse, broaden the search (at most twice) or stop. Skill extraction fans out with `Send`, one branch per 15 postings." |
| 0:50–1:20 | `clarification.py` `interrupt(...)`, `runner.py` `Command(resume=...)`, then the UI's clarification screen for "Find engineers in Texas" | "Vague requests pause with `interrupt()`. The run is checkpointed and resumes on the same thread with `Command(resume=answers)`. Here it asks which engineering discipline and which city." |
| 1:20–1:40 | UI plan approval screen | "The second pause: nothing is fetched until I approve or edit the plan. The jobs API is a LangChain `@tool` bound to Gemini, which picks the queries; code caps the calls." |
| 1:40–2:20 | UI brief: rating box, a finding, click a footnote number, Sources highlight | "Every number is computed in Python. The model only rewords numbered facts, and any sentence with a number that isn't in the facts is rejected. Each finding shows its confidence and links to the exact postings behind it." |
| 2:20–2:45 | Brief 'How it was researched', then `docs/DECISIONS.md` | "The brief is honest about thin data: low pay disclosure, snippet-only descriptions, demand not supply, and any LLM fallbacks during the run. Trade-offs are logged in the decision log." |
| 2:45–3:00 | `samples/` folder | "Two recorded runs are in samples/, one clear and one ambiguous, each as JSON and Markdown. Thanks." |

Tips: record at 1280×800 or larger; keep the browser zoom at 100%; a run takes a few minutes, so use a finished brief rather than waiting on camera.
