"""Relevance evaluation: deterministic rules first, the LLM only for undecided postings.

Runs after every fetch round on postings that have no verdict yet, so the sufficiency decision
counts relevant postings, not raw hits.
"""

from __future__ import annotations

import logging

from app.config import Settings
from app.graph.state import ScoutState
from app.llm.client import LLMError, StructuredLLM
from app.llm.prompts import RELEVANCE_SYSTEM, RELEVANCE_USER
from app.processing.relevance import evidence_is_grounded, fallback_verdict, rule_verdict
from app.schemas import Confidence, Posting, RelevanceBatchResult, RelevanceVerdict, SearchPlan

log = logging.getLogger(__name__)

RELEVANCE_BATCH_SIZE = 25
SNIPPET_CHARS = 300


def format_postings(postings: list[Posting], chars: int = SNIPPET_CHARS) -> str:
    return "\n".join(
        f"- posting_id: {p.posting_id}\n  title: {p.title}\n  company: {p.company or 'unknown'}\n"
        f"  snippet: {p.description[:chars]}"
        for p in postings
    )


def validate_relevance(
    result: RelevanceBatchResult, batch: list[Posting]
) -> tuple[dict[str, RelevanceVerdict], list[str], list[str]]:
    """Keep verdicts only for ids in this batch; ungrounded evidence is removed, not trusted.
    Returns (verdicts, missing_ids, unknown_ids)."""
    by_id = {p.posting_id: p for p in batch}
    verdicts: dict[str, RelevanceVerdict] = {}
    unknown: list[str] = []
    for v in result.verdicts:
        posting = by_id.get(v.posting_id)
        if posting is None:
            unknown.append(v.posting_id)
            continue
        if v.posting_id in verdicts:
            continue  # first verdict wins on duplicates
        evidence = v.evidence if evidence_is_grounded(v.evidence, posting) else None
        verdicts[v.posting_id] = v.model_copy(update={"evidence": evidence, "method": "llm"})
    missing = [pid for pid in by_id if pid not in verdicts]
    return verdicts, missing, unknown


def unassessed(posting: Posting) -> RelevanceVerdict:
    return RelevanceVerdict(
        posting_id=posting.posting_id, relevant=False, matched_role=None,
        reason="Not assessed: the model returned no verdict for this posting",
        confidence=Confidence.LOW, method="unassessed",
    )


class RelevanceNodes:
    def __init__(self, llm: StructuredLLM, settings: Settings):
        self.llm = llm
        self.settings = settings

    def _judge(self, plan: SearchPlan, batch: list[Posting]) -> RelevanceBatchResult:
        return self.llm.structured(
            RelevanceBatchResult,
            RELEVANCE_SYSTEM,
            RELEVANCE_USER.format(
                role=plan.role, variants=", ".join(plan.title_variants), postings=format_postings(batch)
            ),
            tier="extraction",
        )

    def assess_relevance(self, state: ScoutState) -> dict:
        plan: SearchPlan = state["plan"]
        done = state.get("relevance") or {}
        pending = [p for pid, p in sorted((state.get("postings") or {}).items()) if pid not in done]

        verdicts: dict[str, RelevanceVerdict] = {}
        uncertain: list[Posting] = []
        for posting in pending:
            verdict = rule_verdict(posting, plan)
            if verdict is None:
                uncertain.append(posting)
            else:
                verdicts[posting.posting_id] = verdict

        errors: list[str] = []
        for start in range(0, len(uncertain), RELEVANCE_BATCH_SIZE):
            batch = uncertain[start : start + RELEVANCE_BATCH_SIZE]
            try:
                got, missing, unknown = validate_relevance(self._judge(plan, batch), batch)
                if missing:  # one targeted retry for the postings the model skipped
                    retry_batch = [p for p in batch if p.posting_id in missing]
                    again, missing, more_unknown = validate_relevance(self._judge(plan, retry_batch), retry_batch)
                    got.update(again)
                    unknown += more_unknown
                if unknown:
                    log.warning("Relevance: ignored %d verdicts for unknown posting ids", len(unknown))
                    errors.append(f"Relevance check ignored {len(unknown)} verdict(s) for postings that do not exist")
                verdicts.update(got)
                for posting in batch:
                    if posting.posting_id in missing:
                        verdicts[posting.posting_id] = unassessed(posting)
                if missing:
                    errors.append(f"{len(missing)} posting(s) could not be assessed for relevance and were excluded")
            except LLMError as exc:
                log.warning("Relevance LLM unavailable for %d postings: %s", len(batch), exc)
                errors.append(
                    f"Relevance model unavailable for {len(batch)} posting(s); used a strict title rule instead"
                )
                verdicts.update({p.posting_id: fallback_verdict(p, plan) for p in batch})

        relevant_total = sum(1 for v in {**done, **verdicts}.values() if v.relevant)
        log.info(
            "Relevance: %d by rule, %d by model/fallback; %d relevant overall",
            len(pending) - len(uncertain), len(uncertain), relevant_total,
        )
        update: dict = {"relevance": verdicts, "stage": "assess_relevance", "errors": errors}
        attempt = state.get("current_attempt")
        if attempt is not None:  # close the fetch round now that its relevant count is known
            update["search_attempts"] = [attempt.model_copy(update={"relevant_after_round": relevant_total})]
            update["current_attempt"] = None
        return update
