"""Run one full agent session with real APIs and save it to samples/<name>/.

The two human-in-the-loop pauses are answered from the command line arguments, so a sample run
is reproducible and the answers are recorded next to the brief:

    python -m scripts.run_sample data-analyst-bangalore --role "Data Analyst" --location Bangalore
    python -m scripts.run_sample engineers-texas --text "Find engineers in Texas" \
        --answer role=Software Engineer --answer location=Austin

``--answer field=value`` answers any clarifying question whose ``field`` matches (role, location,
seniority, ...). Plans are approved as proposed. Writes brief.json, brief.md and run.json (the
request, every question asked with its answer, the plan, search rounds and errors).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from app.config import REPO_ROOT, get_settings
from app.graph.builder import build_graph
from app.graph.runner import ScoutRunner
from app.llm.client import ChatModelLLM
from app.logging_setup import configure_logging
from app.schemas import HiringRequest

MAX_PAUSES = 8


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", help="folder name under samples/")
    ap.add_argument("--role")
    ap.add_argument("--location")
    ap.add_argument("--text", help="free-text request instead of role/location")
    ap.add_argument("--answer", action="append", default=[], metavar="FIELD=VALUE")
    args = ap.parse_args()

    answers_by_field = dict(a.split("=", 1) for a in args.answer)
    configure_logging("WARNING")
    settings = get_settings()
    runner = ScoutRunner(build_graph(ChatModelLLM(settings), settings, InMemorySaver()))
    request = HiringRequest(role=args.role, location=args.location, raw_text=args.text)

    view = runner.start(request)
    pauses = []
    for _ in range(MAX_PAUSES):
        pause = view.pending
        if not pause:
            break
        if pause["type"] == "clarification":
            reply = {}
            for q in pause["questions"]:
                answer = answers_by_field.get(q["field"]) or answers_by_field.get(q["id"])
                if answer is None:
                    print(f"No --answer for question {q['id']!r} (field {q['field']!r}): {q['question']}", file=sys.stderr)
                    return 2
                reply[q["id"]] = answer
            print(f"Clarification round {pause['round']}: {reply}")
            pauses.append({"pause": pause, "answer": {"answers": reply}})
            view = runner.resume(view.thread_id, {"answers": reply})
        elif pause["type"] == "plan_approval":
            print(f"Plan: {pause['plan']['title_variants']} in {pause['plan']['city']} -> approved")
            pauses.append({"pause": pause, "answer": {"approved": True}})
            view = runner.resume(view.thread_id, {"approved": True})

    out = REPO_ROOT / "samples" / args.name
    out.mkdir(parents=True, exist_ok=True)
    values = view.values
    brief = values.get("brief")
    if brief:
        (out / "brief.json").write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (out / "brief.md").write_text(values.get("brief_markdown") or "", encoding="utf-8")
    run = {
        "status": view.status.value,
        "request": values.get("request"),
        "pauses": pauses,
        "plan": values.get("plan"),
        "search_attempts": values.get("search_attempts"),
        "postings_collected": values.get("postings_collected"),
        "relevant_postings": values.get("relevant_postings"),
        "errors": view.errors,
    }
    (out / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{view.status.value}: {values.get('relevant_postings')} relevant postings -> {Path(out).relative_to(REPO_ROOT)}")
    return 0 if brief else 1


if __name__ == "__main__":
    raise SystemExit(main())
