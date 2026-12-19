from typing import Literal, NotRequired, TypedDict


GraphModelStatus = Literal[
    "PENDING", "SUCCEEDED", "NOT_CONFIGURED", "FAILED", "OUTCOME_UNKNOWN", "INVALID_OUTPUT"
]


class ReviewState(TypedDict):
    request_json: str
    tool_trace_json: str
    skill_text: NotRequired[str]
    parsed_json: NotRequired[str]
    evaluation_json: NotRequired[str]
    model_status: NotRequired[GraphModelStatus]
    model_name: NotRequired[str]
    model_started_at: NotRequired[str]
    assessment_json: NotRequired[str]
    report_json: NotRequired[str]
