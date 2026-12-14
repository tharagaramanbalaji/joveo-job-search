"""Intake, interpretation and the clarification pause (assignment Steps 1 and 2)."""

from __future__ import annotations

import logging
from typing import Any

from langgraph.types import interrupt

from app.config import Settings
from app.domain import is_supported_country
from app.graph.state import ScoutState
from app.llm.client import LLMError, StructuredLLM
from app.llm.prompts import INTERPRET_SYSTEM, INTERPRET_USER
from app.schemas import (
    ClarificationExchange,
    ClarificationQuestion,
    HiringRequest,
    RequestInterpretation,
    RunStatus,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------------------------
# Pure helpers (unit-tested directly)
# ---------------------------------------------------------------------------------------------

def describe_request(req: HiringRequest) -> str:
    parts = []
    if req.raw_text:
        parts.append(f"Free text: {req.raw_text}")
    for label, value in (
        ("Role", req.role),
        ("Location", req.location),
        ("Seniority", req.seniority.value if req.seniority else None),
        ("Work arrangement", req.work_arrangement.value if req.work_arrangement else None),
        ("Number of hires", req.number_of_hires),
        ("Currency", req.currency),
        ("Context", req.additional_context),
    ):
        if value is not None:
            parts.append(f"{label}: {value}")
    return "\n".join(parts) or "(empty)"


def describe_clarifications(rounds: list[ClarificationExchange]) -> str:
    if not rounds:
        return "(none yet)"
    lines = []
    for ex in rounds:
        for q in ex.questions:
            lines.append(f"Round {ex.round} Q: {q.question}\n  A: {ex.answers.get(q.id, '(no answer)')}")
    return "\n".join(lines)


ROLE_QUESTION = ClarificationQuestion(
    id="role",
    field="role",
    question="Which role are you hiring for? Please name the specific job title.",
    options=[],
)
LOCATION_QUESTION = ClarificationQuestion(
    id="location",
    field="location",
    question="Which city should the research cover?",
    options=[],
)


def region_question(region: str) -> ClarificationQuestion:
    return ClarificationQuestion(
        id="location_scope",
        field="location",
        question=f"'{region}' is a whole region. Which city should we research, or do you want all of {region}?",
        options=[f"All of {region}"],
    )


def fallback_interpretation(req: HiringRequest, reason: str) -> RequestInterpretation:
    """Used when the LLM fails entirely: take fields at face value and ask the user to confirm."""
    return RequestInterpretation(
        role=req.role,
        location_city=None,
        location_region=req.location,
        is_clear=False,
        ambiguity_reasons=[f"Automatic interpretation unavailable ({reason})"],
        questions=[],
    )


def apply_guards(
    interp: RequestInterpretation,
    req: HiringRequest,
    rounds_done: int,
    max_rounds: int,
) -> RequestInterpretation:
    """Deterministic checks on top of the LLM's reading. Returns a corrected copy.

    * Missing role or location always blocks; the matching question is guaranteed to be asked.
    * A region without a city blocks until the user has answered at least one round.
    * When the question budget is spent, proceed if role + some location exist (recording an
      assumption); otherwise stay unclear so routing ends the run gracefully.
    """
    data = interp.model_copy(deep=True)
    if req.seniority:  # explicit user fields beat model guesses
        data.seniority = req.seniority
    if req.work_arrangement:
        data.work_arrangement = req.work_arrangement

    has_role = bool(data.role)
    has_location = bool(data.location_city or data.location_region)
    region_only = bool(data.location_region and not data.location_city)

    blockers: list[ClarificationQuestion] = []
    if not has_role:
        blockers.append(ROLE_QUESTION)
    if not has_location:
        blockers.append(LOCATION_QUESTION)
    elif region_only and rounds_done == 0:
        blockers.append(region_question(data.location_region))

    if blockers:
        data.is_clear = False

    if not data.is_clear:
        questions = list(data.questions)
        covered = {q.field for q in questions}
        for q in blockers:
            if q.field not in covered:
                questions.insert(0, q)
        if not questions:
            questions = [ROLE_QUESTION if not has_role else LOCATION_QUESTION]
        data.questions = _unique_ids(questions)[:3]

    if not data.is_clear and rounds_done >= max_rounds:
        # Question budget spent: never ask again. Proceed if usable, otherwise routing ends the run.
        data.questions = []
        if has_role and has_location:
            where = data.location_city or f"all of {data.location_region}"
            data.assumptions.append(
                f"Proceeded after {rounds_done} clarification round(s) without a fully clear answer; "
                f"researching '{data.role}' in {where}."
            )
            data.is_clear = True
        else:
            missing = [name for name, ok in (("role", has_role), ("location", has_location)) if not ok]
            data.ambiguity_reasons.append(f"Still missing after {rounds_done} round(s): {', '.join(missing)}")

    if data.is_clear:
        data.questions = []
    return data


def _unique_ids(questions: list[ClarificationQuestion]) -> list[ClarificationQuestion]:
    seen: set[str] = set()
    out = []
    for q in questions:
        qid, n = q.id or "q", 2
        while qid in seen:
            qid, n = f"{q.id}_{n}", n + 1
        seen.add(qid)
        out.append(q.model_copy(update={"id": qid}))
    return out


def normalize_answers(raw: Any, questions: list[ClarificationQuestion]) -> dict[str, str]:
    """Accept {"answers": {...}}, {id: answer}, or a bare string (applied to the first question)."""
    if isinstance(raw, dict) and isinstance(raw.get("answers"), dict):
        raw = raw["answers"]
    ids = [q.id for q in questions]
    if isinstance(raw, str):
        return {ids[0]: raw.strip()} if raw.strip() and ids else {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, value in raw.items():
        if key in ids and value is not None and str(value).strip():
            out[key] = str(value).strip()
    return out


# ---------------------------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------------------------

class ClarificationNodes:
    def __init__(self, llm: StructuredLLM, settings: Settings):
        self.llm = llm
        self.settings = settings

    def intake(self, state: ScoutState) -> dict:
        req = state["request"]
        if not req.has_any_input():
            return {
                "status": RunStatus.FAILED,
                "stage": "intake",
                "errors": ["The request is empty: provide at least a role or a location."],
            }
        return {
            "status": RunStatus.RUNNING,
            "stage": "intake",
            "clarification_round": 0,
            "search_round": 0,
            "plan_revisions": 0,
            "duplicates_removed": 0,
        }

    def interpret(self, state: ScoutState) -> dict:
        req = state["request"]
        rounds = state.get("clarifications", [])
        update: dict = {"stage": "interpret"}
        try:
            interp = self.llm.structured(
                RequestInterpretation,
                INTERPRET_SYSTEM,
                INTERPRET_USER.format(request=describe_request(req), clarifications=describe_clarifications(rounds)),
            )
        except LLMError as exc:
            log.warning("interpret: LLM unavailable, falling back to literal reading: %s", exc)
            interp = fallback_interpretation(req, "language model error")
            update["errors"] = [f"Request interpretation fell back to literal reading: {exc}"]

        interp = apply_guards(interp, req, len(rounds), self.settings.max_clarification_rounds)

        if interp.is_clear and not is_supported_country(interp.country_code):
            update["status"] = RunStatus.FAILED
            update["errors"] = update.get("errors", []) + [
                f"Location country '{interp.country_code or 'unknown'}' is not covered by the jobs data source."
            ]
        update["interpretation"] = interp
        return update

    def clarify(self, state: ScoutState) -> dict:
        """Human-in-the-loop pause #1. Everything before ``interrupt`` is re-run on resume, so this
        node only reads state before pausing and writes state after the answer arrives."""
        interp = state["interpretation"]
        round_no = state.get("clarification_round", 0) + 1
        answer = interrupt(
            {
                "type": "clarification",
                "round": round_no,
                "max_rounds": self.settings.max_clarification_rounds,
                "reasons": interp.ambiguity_reasons,
                "questions": [q.model_dump() for q in interp.questions],
            }
        )
        answers = normalize_answers(answer, interp.questions)
        return {
            "clarifications": [ClarificationExchange(round=round_no, questions=interp.questions, answers=answers)],
            "clarification_round": round_no,
            "status": RunStatus.RUNNING,
            "stage": "clarify",
        }
