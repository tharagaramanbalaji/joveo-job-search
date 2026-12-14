"""Batched, parallel skill extraction (assignment Step 4; ``Send`` API is a recommended extra).

``dispatch_skill_batches`` fans the relevant postings out into batches with ``Send``; each branch
runs ``extract_skill_batch`` independently and appends validated results to state, so one failed
batch never discards another's work. Batching also bounds the context per LLM call, which is
what keeps runs with more than 200 postings inside the model's limits.
"""

from __future__ import annotations

import logging

from langgraph.types import Send

from app.config import Settings
from app.graph.state import ScoutState, SkillBatchInput
from app.llm.client import LLMError, StructuredLLM
from app.llm.prompts import SKILLS_SYSTEM, SKILLS_USER
from app.processing.relevance import evidence_is_grounded
from app.processing.skills import canonical_skill, is_generic, mentioned_in
from app.schemas import Posting, PostingSkillSet, RunStatus, SkillBatchResult, SkillMention

log = logging.getLogger(__name__)


def relevant_postings(state: ScoutState) -> list[Posting]:
    verdicts = state.get("relevance") or {}
    return [p for pid, p in sorted((state.get("postings") or {}).items()) if verdicts.get(pid) and verdicts[pid].relevant]


def make_batches(postings: list[Posting], size: int) -> list[list[Posting]]:
    return [postings[i : i + size] for i in range(0, len(postings), size)]


def format_for_extraction(postings: list[Posting]) -> str:
    return "\n".join(f"- posting_id: {p.posting_id}\n  title: {p.title}\n  text: {p.description}" for p in postings)


def validate_skills(result: SkillBatchResult, batch: list[Posting]) -> tuple[list[PostingSkillSet], list[str], int]:
    """Turn raw LLM output into validated skill sets.

    * entries for ids outside the batch are dropped (counted as ``unknown``)
    * generic phrases ("reports", "analysis") are discarded
    * each skill must be mentioned in the posting text, otherwise it is dropped
    * each canonical skill is kept once per posting (first phrase wins)
    Returns (skill_sets, missing_ids, unknown_count).
    """
    by_id = {p.posting_id: p for p in batch}
    sets: dict[str, PostingSkillSet] = {}
    unknown = 0
    for entry in result.postings:
        posting = by_id.get(entry.posting_id)
        if posting is None:
            unknown += 1
            continue
        if entry.posting_id in sets:
            continue
        seen: set[str] = set()
        mentions, dropped = [], []
        for skill in entry.skills:
            phrase = (skill.phrase or "").strip()
            if not phrase or is_generic(phrase):
                continue
            canonical, known = canonical_skill(phrase)
            if not mentioned_in(posting, phrase, canonical):
                dropped.append(phrase)
                continue
            if canonical.lower() in seen:
                continue
            seen.add(canonical.lower())
            evidence = skill.evidence if evidence_is_grounded(skill.evidence, posting) else None
            mentions.append(SkillMention(canonical=canonical, phrase=phrase, kind=skill.kind, known=known, evidence=evidence))
        sets[entry.posting_id] = PostingSkillSet(
            posting_id=entry.posting_id, seniority=entry.seniority, skills=mentions, dropped_phrases=dropped
        )
    missing = [pid for pid in by_id if pid not in sets]
    return list(sets.values()), missing, unknown


class ExtractionNodes:
    def __init__(self, llm: StructuredLLM, settings: Settings):
        self.llm = llm
        self.settings = settings

    # ---- fan-out --------------------------------------------------------------------------
    def start_analysis(self, state: ScoutState) -> dict:
        return {"stage": "start_analysis", "status": RunStatus.RUNNING}

    def dispatch_skill_batches(self, state: ScoutState):
        """Conditional edge: one ``Send`` per batch of relevant postings, or straight to analysis."""
        postings = relevant_postings(state)
        if not postings:
            return "analyse"
        batches = make_batches(postings, self.settings.extraction_batch_size)
        log.info("Extracting skills from %d postings in %d batches", len(postings), len(batches))
        return [
            Send("extract_skill_batch", SkillBatchInput(batch_index=i, role=state["plan"].role, postings=batch))
            for i, batch in enumerate(batches)
        ]

    # ---- one branch -----------------------------------------------------------------------
    def _call(self, role: str, batch: list[Posting]) -> SkillBatchResult:
        return self.llm.structured(
            SkillBatchResult,
            SKILLS_SYSTEM,
            SKILLS_USER.format(role=role, postings=format_for_extraction(batch)),
            tier="extraction",
        )

    def _extract(self, role: str, batch: list[Posting], depth: int = 0) -> tuple[list[PostingSkillSet], list[str], list[str]]:
        """Returns (skill_sets, failed_ids, notes). On failure, split once and retry the halves,
        so one problematic posting cannot sink its whole batch."""
        try:
            sets, missing, unknown = validate_skills(self._call(role, batch), batch)
        except LLMError as exc:
            if len(batch) > 1 and depth == 0:
                mid = len(batch) // 2
                left = self._extract(role, batch[:mid], depth + 1)
                right = self._extract(role, batch[mid:], depth + 1)
                return left[0] + right[0], left[1] + right[1], [f"batch split after error: {exc}"] + left[2] + right[2]
            return [], [p.posting_id for p in batch], [f"extraction failed for {len(batch)} posting(s): {exc}"]

        notes = [f"ignored {unknown} result(s) for unknown posting ids"] if unknown else []
        if missing and depth == 0:
            retry = [p for p in batch if p.posting_id in missing]
            more, still_missing, more_notes = self._extract(role, retry, depth + 1)
            return sets + more, still_missing, notes + [f"retried {len(retry)} skipped posting(s)"] + more_notes
        return sets, missing, notes

    def extract_skill_batch(self, batch_input: SkillBatchInput) -> dict:
        sets, failed, notes = self._extract(batch_input["role"], batch_input["postings"])
        label = f"Skill batch {batch_input['batch_index'] + 1}"
        errors = [f"{label}: {n}" for n in notes if "failed" in n or "unknown" in n]
        if failed:
            errors.append(f"{label}: {len(failed)} posting(s) excluded from skill counts after retries")
        return {"skill_results": sets, "failed_skill_posting_ids": failed, "errors": errors}
