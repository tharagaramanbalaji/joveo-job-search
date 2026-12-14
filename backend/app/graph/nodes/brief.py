"""Brief node: facts -> LLM narrative (validated, one corrective retry) -> MarketBrief -> Markdown."""

from __future__ import annotations

import logging

from app.config import Settings
from app.graph.nodes.extraction import relevant_postings
from app.graph.state import ScoutState
from app.llm.client import LLMError, StructuredLLM
from app.llm.prompts import BRIEF_SYSTEM, BRIEF_USER
from app.report.brief import assemble_brief, validate_narrative
from app.report.facts import Fact, allowed_numbers, build_facts
from app.report.markdown import render_markdown
from app.schemas import BriefNarrative, RunStatus

log = logging.getLogger(__name__)


def format_facts(facts: list[Fact]) -> str:
    return "\n".join(f"{f.id} | {f.confidence.value} | {f.supporting_postings} | {f.text} | {f.caveat or '-'}" for f in facts)


class BriefNodes:
    def __init__(self, llm: StructuredLLM, settings: Settings):
        self.llm = llm
        self.settings = settings

    def _narrate(self, prompt_args: dict, problems: list[str]) -> BriefNarrative | None:
        extra = ("\nYour previous answer was rejected for these reasons; fix them:\n- " + "\n- ".join(problems)) if problems else ""
        try:
            return self.llm.structured(BriefNarrative, BRIEF_SYSTEM, BRIEF_USER.format(**prompt_args, problems=extra))
        except LLMError as exc:
            log.warning("Brief narrative failed: %s", exc)
            return None

    def write_brief(self, state: ScoutState) -> dict:
        plan = state["plan"]
        postings = [state["postings"][p.posting_id] for p in relevant_postings(state)]  # normalized salaries
        facts = build_facts(plan, postings, len(state.get("postings") or {}), state["demand"],
                            state["compensation"], state["skills"], state["outlook"])
        where = plan.city if plan.location_scope == "city" else (plan.region or plan.city)
        allowed = allowed_numbers(facts, [plan.role, where, str(plan.max_days_old)])
        label = state["outlook"].label
        args = {"role": plan.role, "location": where, "facts": format_facts(facts), "label": label.value}

        narrative = self._narrate(args, [])
        llm_used = narrative is not None
        accepted, problems = validate_narrative(narrative, facts, allowed, label)
        if llm_used and problems:
            log.info("Brief narrative rejected (%d problems); retrying once", len(problems))
            retry = self._narrate(args, problems)
            if retry is not None:
                accepted, problems = validate_narrative(retry, facts, allowed, label)

        brief = assemble_brief(state=state, postings=postings, facts=facts, accepted=accepted,
                               problems=problems, llm_used=llm_used)
        log.info("Brief written: %d insights, prose=%s", len(brief.insights), brief.narrative_source)
        return {
            "brief": brief,
            "brief_markdown": render_markdown(brief),
            "status": RunStatus.COMPLETED,
            "stage": "write_brief",
        }
