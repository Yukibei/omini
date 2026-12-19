package com.omini.api.execution;

import java.time.OffsetDateTime;
import java.util.UUID;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;

public final class ExecutionProtocol {
    private ExecutionProtocol() {}

    public enum ErrorCode {
        PARSER_NOT_READY, DEADLINE_EXCEEDED, INVALID_REQUEST, INVALID_RESPONSE,
        IDENTITY_MISMATCH, HTTP_UNAVAILABLE, TRANSPORT_ERROR, INTERRUPTED, LEASE_EXPIRED,
        SQL_PARSE_ERROR, STATEMENT_LIMIT, PARSER_ERROR, PARSER_OUTPUT_LIMIT, UNSUPPORTED_CONFIGURATION,
        ATTEMPT_CONFLICT
    }

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record ReviewInput(
            UUID runId, UUID ticketId, UUID revisionId, UUID traceId, int attemptNumber,
            UUID attemptToken,
            String businessId, String dialect, String targetEnvironment, String sqlText,
            String businessContext, String ruleVersion, String skillVersion, String modelProfile,
            OffsetDateTime deadlineAt) {}

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record Rejection(
            UUID runId, UUID revisionId, UUID traceId, Integer attemptNumber, UUID attemptToken,
            String status, ErrorCode errorCode, String message) {
        public boolean matches(ReviewInput input) {
            return input.runId().equals(runId) && input.revisionId().equals(revisionId)
                    && input.traceId().equals(traceId)
                    && Integer.valueOf(input.attemptNumber()).equals(attemptNumber)
                    && input.attemptToken().equals(attemptToken);
        }
    }

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record ReviewReport(
            UUID runId, UUID revisionId, UUID traceId, int attemptNumber, UUID attemptToken,
            @NotNull @Pattern(regexp="SUCCEEDED") String status,
            @NotBlank @Size(max=128) String parserVersion,
            @NotBlank @Size(max=128) String normalizationVersion,
            @NotBlank @Size(max=100000) String normalizedSql,
            @NotNull @Pattern(regexp="[0-9a-f]{64}") String templateFingerprint,
            @Min(0) @Max(10) Integer riskScore,
            @NotNull @Pattern(regexp="UNKNOWN|LOW|MEDIUM|HIGH|CRITICAL") String riskLevel,
            @NotNull @AssertTrue Boolean needsHumanReview,
            @NotBlank @Size(max=4000) String summary,
            @NotNull @Size(min=1,max=10) List<@NotBlank @Size(max=1000) String> uncertainties,
            @NotNull @Size(min=1,max=10) List<@NotBlank @Size(max=1000) String> recommendations,
            @NotNull @Size(max=100) List<@NotNull @Valid RuleFinding> findings,
            @NotNull @Size(max=20) List<@NotNull @Valid ToolTrace> toolTrace,
            @NotNull @Size(min=1,max=50) List<@NotNull @Valid StatementEvidence> statements,
            @NotBlank @Size(max=128) String ruleVersion,
            @NotBlank @Size(max=128) String skillVersion,
            @NotNull @Pattern(regexp="disabled|openai-compatible") String modelProfile,
            @NotBlank @Size(max=128) String modelName,
            @NotNull @Pattern(regexp="AGENT|RULES_ONLY") String analysisMode,
            @NotNull Boolean degraded,
            @NotNull @Pattern(regexp="SUCCEEDED|NOT_CONFIGURED|FAILED|OUTCOME_UNKNOWN|INVALID_OUTPUT") String modelStatus,
            @NotNull @Pattern(regexp="NOT_CONFIGURED") String explainStatus,
            @Min(0) int warningCount) {
        public boolean matches(ReviewInput input) {
            return input.runId().equals(runId) && input.revisionId().equals(revisionId)
                    && input.traceId().equals(traceId)
                    && input.attemptNumber() == attemptNumber
                    && input.attemptToken().equals(attemptToken)
                    && "SUCCEEDED".equals(status) && input.ruleVersion().equals(ruleVersion)
                    && input.skillVersion().equals(skillVersion)
                    && input.modelProfile().equals(modelProfile);
        }
    }

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record RuleFinding(
            @Min(1) @Max(50) int statementIndex, @NotBlank @Size(max=128) String code,
            @NotNull @Pattern(regexp="INFO|LOW|MEDIUM|HIGH|CRITICAL") String severity,
            @NotBlank @Size(max=2000) String message,
            @NotNull @Pattern(regexp="RULE|MODEL") String source) {}

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record ToolTrace(
            @NotBlank @Size(max=128) String name, @NotBlank @Size(max=128) String version,
            @NotNull @Pattern(regexp="SUCCEEDED|SKIPPED|FAILED|OUTCOME_UNKNOWN") String status,
            @Min(0) int durationMs, @Size(max=128) String errorCode,
            @Min(0) Integer inputTokens, @Min(0) Integer outputTokens) {}

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record TableReference(
            @NotNull @Size(max=128) String schemaName, @NotBlank @Size(max=128) String tableName) {}

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record StatementEvidence(
            @Min(1) @Max(50) int index,
            @NotNull @Pattern(regexp="SELECT|SELECT_SET|UPDATE|DELETE|INSERT|DDL|OTHER") String kind,
            Boolean hasWhere,
            @NotNull @Pattern(regexp="NONE|CONSTANT_TRUE|OR_WITH_AND|DROP_DATABASE|DROP_TABLE|TRUNCATE_TABLE|DROP_COLUMN") String feature,
            @NotNull @Size(max=100) List<@NotNull @Valid TableReference> tables,
            @NotBlank @Size(max=100000) String normalizedSql,
            @NotNull @Pattern(regexp="[0-9a-f]{64}") String templateFingerprint) {}

    public record InputError(String code, String message) {}
    public record ClaimedReview(UUID token, ReviewInput input) {}
    public record CallResult(ErrorCode errorCode, boolean outcomeUnknown, Integer httpStatus,
            ReviewReport report) {
        public CallResult(ErrorCode errorCode, boolean outcomeUnknown, Integer httpStatus) {
            this(errorCode, outcomeUnknown, httpStatus, null);
        }
    }

    public record AttemptView(
            int attemptNumber, String ruleVersion, String skillVersion, String modelProfile,
            OffsetDateTime startedAt, OffsetDateTime deadlineAt, OffsetDateTime finishedAt,
            String errorCode, boolean outcomeUnknown, OffsetDateTime responseReceivedAt,
            String responseCode, Boolean responseOutcomeUnknown, Integer responseHttpStatus,
            Boolean responseLate) {}
}
