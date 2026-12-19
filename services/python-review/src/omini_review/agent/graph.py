from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from .nodes import (
    build_report_node,
    evaluate_rules_node,
    load_skill_node,
    model_error_handler,
    model_review_node,
    parse_sql_node,
    prepare_model_node,
)
from .state import ReviewState


def _retry_rate_limit(error: Exception) -> bool:
    return getattr(error, "status_code", None) == 429


def _route_model(state: ReviewState) -> str:
    return "model_review" if state["model_status"] == "PENDING" else "build_report"


def build_review_graph(checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    builder = StateGraph(ReviewState)
    builder.add_node("load_skill", load_skill_node)
    builder.add_node("parse_sql", parse_sql_node)
    builder.add_node("evaluate_rules", evaluate_rules_node)
    builder.add_node("prepare_model", prepare_model_node)
    builder.add_node(
        "model_review",
        model_review_node,
        retry_policy=RetryPolicy(
            max_attempts=2, retry_on=_retry_rate_limit,
            initial_interval=0.25, backoff_factor=1, max_interval=0.25, jitter=False,
        ),
        error_handler=model_error_handler,
        timeout=93,
    )
    builder.add_node("build_report", build_report_node)
    builder.add_edge(START, "load_skill")
    builder.add_edge("load_skill", "parse_sql")
    builder.add_edge("parse_sql", "evaluate_rules")
    builder.add_edge("evaluate_rules", "prepare_model")
    builder.add_conditional_edges(
        "prepare_model", _route_model,
        {"model_review": "model_review", "build_report": "build_report"},
    )
    builder.add_edge("model_review", "build_report")
    builder.add_edge("build_report", END)
    return builder.compile(checkpointer=checkpointer)
