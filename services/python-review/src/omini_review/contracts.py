from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictStr


Identifier = Annotated[StrictStr, Field(min_length=1, max_length=128, pattern=r"^\S+$")]
FailureCode = Literal[
    "PARSER_NOT_READY", "DEADLINE_EXCEEDED", "SQL_PARSE_ERROR", "STATEMENT_LIMIT",
    "PARSER_ERROR", "PARSER_OUTPUT_LIMIT", "UNSUPPORTED_CONFIGURATION", "ATTEMPT_CONFLICT",
]
ModelProfile = Literal["disabled", "openai-compatible"]
ModelStatus = Literal["SUCCEEDED", "NOT_CONFIGURED", "FAILED", "OUTCOME_UNKNOWN", "INVALID_OUTPUT"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class HealthResponse(Contract):
    service: Literal["python-review"] = "python-review"
    status: Literal["ok"] = "ok"
    checked_at: AwareDatetime


class ReviewRequest(Contract):
    run_id: UUID
    ticket_id: UUID
    revision_id: UUID
    trace_id: UUID
    attempt_number: Annotated[int, Field(strict=True, ge=1)]
    attempt_token: UUID
    business_id: Identifier
    dialect: Literal["tidb"]
    target_environment: Literal["isolated"]
    sql_text: Annotated[StrictStr, Field(min_length=1, max_length=100000, pattern=r"\S")]
    business_context: Annotated[StrictStr, Field(max_length=4000)]
    rule_version: Identifier
    skill_version: Identifier
    model_profile: ModelProfile
    deadline_at: AwareDatetime


class ReviewRejected(Contract):
    run_id: UUID
    revision_id: UUID
    trace_id: UUID
    attempt_number: int
    attempt_token: UUID
    status: Literal["REJECTED"] = "REJECTED"
    error_code: FailureCode
    message: str = "评审未完成，请根据错误码检查输入或解析工具"


class RuleFinding(Contract):
    statement_index: Annotated[int, Field(strict=True, ge=1, le=50)]
    code: Identifier
    severity: Literal["INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
    message: Annotated[StrictStr, Field(min_length=1, max_length=2000)]
    source: Literal["RULE", "MODEL"]


class ModelFinding(Contract):
    statement_index: Annotated[int, Field(strict=True, ge=1, le=50)]
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    rationale: Annotated[StrictStr, Field(min_length=1, max_length=1500)]


ReportNote = Annotated[StrictStr, Field(min_length=1, max_length=1000)]


class ModelAssessment(Contract):
    risk_level: Literal["UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
    summary: Annotated[StrictStr, Field(min_length=1, max_length=2000)]
    findings: list[ModelFinding] = Field(max_length=20)
    uncertainties: list[ReportNote] = Field(min_length=1, max_length=10)
    recommendations: list[ReportNote] = Field(min_length=1, max_length=10)


class RuleEvaluation(Contract):
    risk_score: Annotated[int, Field(strict=True, ge=0, le=10)] | None
    risk_level: Literal["UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
    findings: list[RuleFinding] = Field(max_length=100)
    summary: Annotated[StrictStr, Field(min_length=1, max_length=2000)]


class ToolTrace(Contract):
    name: Identifier
    version: Identifier
    status: Literal["SUCCEEDED", "SKIPPED", "FAILED", "OUTCOME_UNKNOWN"]
    duration_ms: Annotated[int, Field(strict=True, ge=0)]
    error_code: Identifier | None = None
    input_tokens: Annotated[int, Field(strict=True, ge=0)] | None = None
    output_tokens: Annotated[int, Field(strict=True, ge=0)] | None = None


class TableReference(Contract):
    schema_name: Annotated[StrictStr, Field(max_length=128)]
    table_name: Annotated[StrictStr, Field(min_length=1, max_length=128)]


class StatementEvidence(Contract):
    index: Annotated[int, Field(strict=True, ge=1, le=50)]
    kind: Literal["SELECT", "SELECT_SET", "UPDATE", "DELETE", "INSERT", "DDL", "OTHER"]
    has_where: bool | None
    feature: Literal["NONE", "CONSTANT_TRUE", "OR_WITH_AND", "DROP_DATABASE", "DROP_TABLE", "TRUNCATE_TABLE", "DROP_COLUMN"]
    tables: list[TableReference] = Field(max_length=100)
    normalized_sql: Annotated[StrictStr, Field(min_length=1, max_length=100000)]
    template_fingerprint: Annotated[StrictStr, Field(pattern=r"^[0-9a-f]{64}$")]


class ModelEvidence(Contract):
    business_context: StrictStr
    parser_version: Identifier
    normalization_version: Identifier
    statements: list[StatementEvidence]
    rule_findings: list[RuleFinding]
    rule_risk_level: Literal["UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"]


class ReviewReport(Contract):
    run_id: UUID
    revision_id: UUID
    trace_id: UUID
    attempt_number: Annotated[int, Field(strict=True, ge=1)]
    attempt_token: UUID
    status: Literal["SUCCEEDED"] = "SUCCEEDED"
    parser_version: Identifier
    normalization_version: Identifier
    normalized_sql: Annotated[StrictStr, Field(min_length=1, max_length=100000)]
    template_fingerprint: Annotated[StrictStr, Field(min_length=1, max_length=128)]
    risk_score: Annotated[int, Field(strict=True, ge=0, le=10)] | None
    risk_level: Literal["UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
    needs_human_review: bool
    summary: Annotated[StrictStr, Field(min_length=1, max_length=4000)]
    uncertainties: list[ReportNote] = Field(min_length=1, max_length=10)
    recommendations: list[ReportNote] = Field(min_length=1, max_length=10)
    findings: list[RuleFinding] = Field(max_length=100)
    tool_trace: list[ToolTrace] = Field(max_length=20)
    statements: list[StatementEvidence] = Field(min_length=1, max_length=50)
    rule_version: Identifier
    skill_version: Identifier
    model_profile: ModelProfile
    model_name: Identifier
    analysis_mode: Literal["AGENT", "RULES_ONLY"]
    degraded: bool
    model_status: ModelStatus
    explain_status: Literal["NOT_CONFIGURED"] = "NOT_CONFIGURED"
    warning_count: Annotated[int, Field(strict=True, ge=0)]


class InputError(Contract):
    code: Literal["INVALID_REQUEST"] = "INVALID_REQUEST"
    message: str = "请求字段、类型或长度不符合评审接口约定"
