"""Assembles the StateGraph.

Current shape (Phase 3; relevance, analysis and the brief replace ``analyse`` in later phases):

    START -> intake -?-> interpret -?-> plan -> approve_plan -?-> fetch_postings -> process_postings
                          |  ^                  ^    |                 ^                   |
                       clarify               revise/invalid        broaden_search <-?- (enough?)
                                                                                         |
    early exits: fail, cancel, no_data                                               analyse -> END
"""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from app.config import Settings, get_settings
from app.graph import routing
from app.graph.nodes import terminal
from app.graph.nodes.clarification import ClarificationNodes
from app.graph.nodes.planning import PlanningNodes
from app.graph.nodes.retrieval import RetrievalNodes
from app.graph.state import ScoutState
from app.llm.client import StructuredLLM
from app.tools.adzuna import AdzunaClient


def build_graph(
    llm: StructuredLLM,
    settings: Settings | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    jobs_client: AdzunaClient | None = None,
):
    settings = settings or get_settings()
    clar = ClarificationNodes(llm, settings)
    planning = PlanningNodes(llm, settings)
    retrieval = RetrievalNodes(llm, settings, jobs_client or AdzunaClient(settings))

    g = StateGraph(ScoutState)
    g.add_node("intake", clar.intake)
    g.add_node("interpret", clar.interpret)
    g.add_node("clarify", clar.clarify)
    g.add_node("plan", planning.plan)
    g.add_node("approve_plan", planning.approve_plan)
    g.add_node("fetch_postings", retrieval.fetch_postings)
    g.add_node("process_postings", retrieval.process_postings)
    g.add_node("broaden_search", retrieval.broaden_search)
    g.add_node("analyse", terminal.analyse_placeholder)
    g.add_node("no_data", terminal.no_data)
    g.add_node("fail", terminal.fail)
    g.add_node("cancel", terminal.cancel)

    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", routing.route_after_intake, ["interpret", "fail"])
    g.add_conditional_edges("interpret", routing.route_after_interpret, ["plan", "clarify", "fail"])
    g.add_edge("clarify", "interpret")
    g.add_edge("plan", "approve_plan")
    g.add_conditional_edges(
        "approve_plan",
        routing.route_after_plan_review,
        ["fetch_postings", "plan", "approve_plan", "cancel"],
    )
    g.add_edge("fetch_postings", "process_postings")
    g.add_conditional_edges(
        "process_postings", routing.route_after_sufficiency, ["analyse", "broaden_search", "no_data"]
    )
    g.add_edge("broaden_search", "fetch_postings")
    g.add_edge("analyse", END)
    g.add_edge("no_data", END)
    g.add_edge("fail", END)
    g.add_edge("cancel", END)

    return g.compile(checkpointer=checkpointer or InMemorySaver())
