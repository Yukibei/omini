package com.omini.api.review;

import java.time.OffsetDateTime;
import java.util.UUID;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

public final class ReviewModels {
    private ReviewModels() {}

    public enum RunStatus { QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED }
    public enum CancellationReason { USER_REQUEST, REVISION_REPLACED }

    public record CreateTicket(
            @NotBlank @Size(max = 100000) String sqlText,
            @NotNull @Size(max = 4000) String businessContext) {}

    public record ReviseTicket(
            @NotNull UUID expectedRevisionId,
            @NotBlank @Size(max = 100000) String sqlText,
            @NotNull @Size(max = 4000) String businessContext) {}

    public enum RiskLevel { UNKNOWN, LOW, MEDIUM, HIGH, CRITICAL }

    public record LabelInput(@NotNull RiskLevel riskLevel,
                             @NotBlank @Size(max = 2000) String reason) {}

    public record HumanLabel(long labelId, UUID runId, String reviewerId, RiskLevel riskLevel,
                             String reason, OffsetDateTime createdAt) {}

    public record TemplateSummary(String fingerprint, String ruleVersion, String skillVersion,
                                  String modelProfile, String modelName, long reviews,
                                  long highRisk, long reviewed, long disagreements) {}

    public record StartRun(@NotNull UUID revisionId, boolean useModel) {}

    public record Ticket(
            UUID ticketId, String businessId, String submitterId, UUID currentRevisionId,
            UUID sessionId, UUID conversationId, OffsetDateTime createdAt) {}

    public record Revision(
            UUID revisionId, UUID ticketId, UUID baseRevisionId, int revisionNumber,
            String sqlText, String businessContext, String dialect, String targetEnvironment,
            OffsetDateTime createdAt) {}

    public record Run(
            UUID runId, UUID ticketId, UUID revisionId, UUID traceId, RunStatus status,
            CancellationReason cancellationReason, String errorCode, boolean outcomeUnknown,
            int attemptNumber, String reportJson, OffsetDateTime createdAt, OffsetDateTime finishedAt) {}
}
