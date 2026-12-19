from datetime import datetime, timezone
from hashlib import sha256

from .contracts import (
    ModelAssessment,
    ModelStatus,
    ReviewReport,
    ReviewRequest,
    RuleEvaluation,
    RuleFinding,
    ToolTrace,
)
from .parser_bridge import ParserFailure, ParserOutput


RULE_VERSION = "rules_05"
_LEVEL_RANK = {"UNKNOWN": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
_LEVEL_SCORE = {"LOW": 2, "MEDIUM": 5, "HIGH": 8, "CRITICAL": 10}
_RULE_UNCERTAINTIES = ("当前规则覆盖有限，未命中规则不代表 SQL 安全。",)
_RULE_RECOMMENDATIONS = ("请审核人结合目标环境、数据量、索引与回滚方案复核；本服务不会执行 SQL。",)


_DESTRUCTIVE_DDL = {
    "DROP_DATABASE": "删除数据库将移除库内对象，请核对目标库、备份与恢复演练记录。",
    "DROP_TABLE": "删除表可能丢失数据，请核对依赖、备份和恢复路径。",
    "TRUNCATE_TABLE": "清空表会移除全部记录，请核对数据保留要求和恢复路径。",
    "DROP_COLUMN": "删除列可能丢失字段数据，请核对读写依赖及历史数据备份。",
}


def evaluate_rules(parsed: ParserOutput) -> RuleEvaluation:
    findings: list[RuleFinding] = []
    for statement in parsed.statements:
        if statement.kind in ("UPDATE", "DELETE") and statement.has_where is False:
            findings.append(RuleFinding(
                statement_index=statement.index, code="WRITE_WITHOUT_WHERE", severity="HIGH",
                message="写语句没有 WHERE；可能影响大量行，实际范围仍受 LIMIT、连接和表数据影响。",
                source="RULE",
            ))
        elif statement.feature == "CONSTANT_TRUE":
            findings.append(RuleFinding(
                statement_index=statement.index, code="WRITE_CONSTANT_TRUE", severity="HIGH",
                message="WHERE 中的常量使整个条件恒真，不能限制写入范围。请复核目标行、连接和 LIMIT。",
                source="RULE",
            ))
        elif statement.feature == "OR_WITH_AND":
            findings.append(RuleFinding(
                statement_index=statement.index, code="WRITE_OR_BRANCH", severity="MEDIUM",
                message="WHERE 最外层为 OR，某一分支中的 AND 约束不会自动作用于其他分支。请逐支核对写入范围。",
                source="RULE",
            ))
        elif statement.feature in _DESTRUCTIVE_DDL:
            findings.append(RuleFinding(
                statement_index=statement.index, code=statement.feature, severity="CRITICAL",
                message=_DESTRUCTIVE_DDL[statement.feature], source="RULE",
            ))
        elif statement.kind == "DDL":
            findings.append(RuleFinding(
                statement_index=statement.index, code="DDL_REQUIRES_REVIEW", severity="MEDIUM",
                message="结构变更需要复核锁、数据量及回滚方案；解析结果无法证明变更安全。",
                source="RULE",
            ))
        elif statement.kind == "OTHER":
            findings.append(RuleFinding(
                statement_index=statement.index, code="RULE_COVERAGE_MISSING", severity="INFO",
                message="此语句已解析，但尚无对应风险规则。",
                source="RULE",
            ))
    level = max(
        (item.severity for item in findings if item.severity != "INFO"),
        default="UNKNOWN", key=_LEVEL_RANK.__getitem__,
    )
    return RuleEvaluation(
        risk_score=_LEVEL_SCORE.get(level), risk_level=level, findings=findings,
        summary="已完成语法解析与有限规则检查；未命中规则不代表安全。风险等级尚未校准。",
    )


def create_report(
    request: ReviewRequest,
    parsed: ParserOutput,
    evaluation: RuleEvaluation,
    assessment: ModelAssessment | None,
    model_status: ModelStatus,
    model_name: str,
    tool_trace: list[ToolTrace],
) -> ReviewReport:
    if request.rule_version != RULE_VERSION:
        raise ParserFailure("UNSUPPORTED_CONFIGURATION")
    if datetime.now(timezone.utc) >= request.deadline_at:
        raise ParserFailure("DEADLINE_EXCEEDED")

    findings = list(evaluation.findings)
    levels = [evaluation.risk_level]
    summary = evaluation.summary
    uncertainties = list(_RULE_UNCERTAINTIES)
    recommendations = list(_RULE_RECOMMENDATIONS)
    if any(item.code == "WRITE_WITHOUT_WHERE" for item in findings):
        recommendations.append("核对是否确需批量写入，并确认预计影响行数和回滚窗口。")
    if any(item.severity == "CRITICAL" for item in findings):
        recommendations.append("先核验对象依赖与可恢复备份，再由负责人确认数据移除范围。")
    if assessment is not None:
        statement_count = len(parsed.statements)
        for finding in assessment.findings:
            if finding.statement_index > statement_count:
                raise ParserFailure("PARSER_ERROR")
            findings.append(RuleFinding(
                statement_index=finding.statement_index, code="MODEL_ASSESSMENT",
                severity=finding.severity, message=finding.rationale, source="MODEL",
            ))
        levels.append(assessment.risk_level)
        levels.extend(finding.severity for finding in assessment.findings)
        summary = assessment.summary
        uncertainties = assessment.uncertainties
        recommendations = assessment.recommendations

    risk_level = max(levels, key=_LEVEL_RANK.__getitem__)
    normalized = ";\n".join(statement.normalized_sql for statement in parsed.statements)
    if len(normalized) > 100000:
        raise ParserFailure("PARSER_OUTPUT_LIMIT")
    fingerprint = sha256(
        (parsed.parser_version + "\n" + parsed.normalization_version + "\n" + normalized).encode()
    ).hexdigest()
    report = ReviewReport(
        run_id=request.run_id, revision_id=request.revision_id, trace_id=request.trace_id,
        attempt_number=request.attempt_number, attempt_token=request.attempt_token,
        parser_version=parsed.parser_version, normalization_version=parsed.normalization_version,
        normalized_sql=normalized, template_fingerprint=fingerprint,
        risk_score=_LEVEL_SCORE.get(risk_level), risk_level=risk_level, needs_human_review=True,
        summary=summary, uncertainties=uncertainties, recommendations=recommendations,
        findings=findings, tool_trace=tool_trace, statements=parsed.statements,
        rule_version=RULE_VERSION, skill_version=request.skill_version,
        model_profile=request.model_profile, model_name=model_name,
        analysis_mode="AGENT" if model_status == "SUCCEEDED" else "RULES_ONLY",
        degraded=model_status != "SUCCEEDED", model_status=model_status,
        warning_count=parsed.warning_count,
    )
    if len(report.model_dump_json().encode()) > 1024 * 1024:
        raise ParserFailure("PARSER_OUTPUT_LIMIT")
    return report
