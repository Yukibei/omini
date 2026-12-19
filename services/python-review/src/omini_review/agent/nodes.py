import logging
import time
from typing import Literal

from langgraph.errors import NodeError
from langgraph.types import Command
from pydantic import TypeAdapter

from ..contracts import ModelAssessment, ModelStatus, ReviewRequest, RuleEvaluation, ToolTrace
from ..parser_bridge import ParserOutput, parse
from ..review import RULE_VERSION, create_report, evaluate_rules
from .model_client import (
    ModelConfigurationError,
    ModelOutputError,
    ModelRequestNotSent,
    assess_sql,
    model_configuration,
)
from .skill import load_skill
from .state import ReviewState


_TRACES = TypeAdapter(list[ToolTrace])


def _request(state: ReviewState) -> ReviewRequest:
    return ReviewRequest.model_validate_json(state["request_json"])


def _append_trace(state: ReviewState, trace: ToolTrace) -> str:
    traces = _TRACES.validate_json(state.get("tool_trace_json", "[]"))
    return _TRACES.dump_json([*traces, trace]).decode()


def load_skill_node(state: ReviewState) -> dict[str, str]:
    started = time.monotonic()
    request = _request(state)
    skill_text = load_skill(request.skill_version)
    return {
        "skill_text": skill_text,
        "tool_trace_json": _append_trace(state, ToolTrace(
            name="sql-risk-review", version=request.skill_version, status="SUCCEEDED",
            duration_ms=int((time.monotonic() - started) * 1000),
        )),
    }


def parse_sql_node(state: ReviewState) -> dict[str, str]:
    started = time.monotonic()
    parsed = parse(_request(state))
    return {
        "parsed_json": parsed.model_dump_json(),
        "tool_trace_json": _append_trace(state, ToolTrace(
            name="tidb-parser", version=parsed.parser_version, status="SUCCEEDED",
            duration_ms=int((time.monotonic() - started) * 1000),
        )),
    }


def evaluate_rules_node(state: ReviewState) -> dict[str, str]:
    started = time.monotonic()
    parsed = ParserOutput.model_validate_json(state["parsed_json"])
    evaluation = evaluate_rules(parsed)
    return {
        "evaluation_json": evaluation.model_dump_json(),
        "tool_trace_json": _append_trace(state, ToolTrace(
            name="sql-risk-rules", version=RULE_VERSION, status="SUCCEEDED",
            duration_ms=int((time.monotonic() - started) * 1000),
        )),
    }


def prepare_model_node(state: ReviewState) -> dict[str, str]:
    request = _request(state)
    try:
        configuration = model_configuration(request.model_profile)
    except ModelConfigurationError as error:
        return _skip_model(state, request, "FAILED", str(error))
    if configuration is None:
        return _skip_model(state, request, "NOT_CONFIGURED", None)
    return {
        "model_status": "PENDING",
        "model_name": configuration.model_name,
        "model_started_at": str(time.time()),
    }


def _skip_model(
    state: ReviewState,
    request: ReviewRequest,
    status: ModelStatus,
    error_code: str | None,
) -> dict[str, str]:
    trace_status: Literal["FAILED", "SKIPPED"] = "FAILED" if status == "FAILED" else "SKIPPED"
    return {
        "model_status": status,
        "model_name": "not-configured",
        "tool_trace_json": _append_trace(state, ToolTrace(
            name="llm-review", version=request.model_profile, status=trace_status,
            duration_ms=0, error_code=error_code,
        )),
    }


async def model_review_node(state: ReviewState) -> dict[str, str]:
    request = _request(state)
    configuration = model_configuration(request.model_profile)
    if configuration is None:
        raise ModelConfigurationError("MODEL_CONFIGURATION_MISSING")
    parsed = ParserOutput.model_validate_json(state["parsed_json"])
    evaluation = RuleEvaluation.model_validate_json(state["evaluation_json"])
    assessment, input_tokens, output_tokens, duration_ms = await assess_sql(
        configuration, request, state["skill_text"], parsed, evaluation,
    )
    return {
        "assessment_json": assessment.model_dump_json(),
        "model_status": "SUCCEEDED",
        "tool_trace_json": _append_trace(state, ToolTrace(
            name="llm-review", version=configuration.model_name, status="SUCCEEDED",
            duration_ms=max(duration_ms, int((time.time() - float(state["model_started_at"])) * 1000)),
            input_tokens=input_tokens, output_tokens=output_tokens,
        )),
    }


def model_error_handler(state: ReviewState, error: NodeError) -> Command:
    return _degraded_report(state, error.error)


def _degraded_report(state: ReviewState, error: BaseException) -> Command:
    status_code = getattr(error, "status_code", None)
    trace_status: Literal["FAILED", "OUTCOME_UNKNOWN"]
    if isinstance(error, ModelOutputError):
        status: ModelStatus = "INVALID_OUTPUT"
        trace_status = "FAILED"
        error_code = str(error)
    elif isinstance(error, ModelRequestNotSent):
        status = "FAILED"
        trace_status = "FAILED"
        error_code = str(error)
    elif isinstance(status_code, int) and 400 <= status_code < 500:
        status = "FAILED"
        trace_status = "FAILED"
        error_code = f"MODEL_HTTP_{status_code}"
    elif isinstance(error, ModelConfigurationError):
        status = "FAILED"
        trace_status = "FAILED"
        error_code = str(error)
    else:
        status = "OUTCOME_UNKNOWN"
        trace_status = "OUTCOME_UNKNOWN"
        cause = error.__cause__ or error
        if isinstance(status_code, int) and 500 <= status_code < 600:
            error_code = f"MODEL_HTTP_{status_code}"
        elif isinstance(error, TimeoutError) or "Timeout" in type(cause).__name__:
            error_code = "MODEL_TIMEOUT"
        elif isinstance(cause, OSError) or "Connect" in type(cause).__name__:
            error_code = "MODEL_CONNECTION_ERROR"
        else:
            error_code = "MODEL_OUTCOME_UNKNOWN"
        logging.getLogger("omini.review").warning(
            "model_unknown run_id=%s type=%s cause=%s code=%s",
            _request(state).run_id, type(error).__name__, type(cause).__name__, error_code,
        )

    started_at = float(state.get("model_started_at", str(time.time())))
    trace = ToolTrace(
        name="llm-review", version=state.get("model_name", "openai-compatible"),
        status=trace_status, duration_ms=max(0, int((time.time() - started_at) * 1000)),
        error_code=error_code,
        input_tokens=error.input_tokens if isinstance(error, ModelOutputError) else None,
        output_tokens=error.output_tokens if isinstance(error, ModelOutputError) else None,
    )
    traces = _append_trace(state, trace)
    return Command(update={"model_status": status, "tool_trace_json": traces}, goto="build_report")


def build_report_node(state: ReviewState) -> dict[str, str]:
    request = _request(state)
    parsed = ParserOutput.model_validate_json(state["parsed_json"])
    evaluation = RuleEvaluation.model_validate_json(state["evaluation_json"])
    model_status = state.get("model_status", "NOT_CONFIGURED")
    assessment_json = state.get("assessment_json")
    assessment = ModelAssessment.model_validate_json(assessment_json) if assessment_json else None
    traces = _TRACES.validate_json(state["tool_trace_json"])
    report = create_report(
        request, parsed, evaluation, assessment, model_status, state.get("model_name", "not-configured"), traces,
    )
    return {"report_json": report.model_dump_json()}
