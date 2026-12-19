package com.omini.api.execution;

import static com.omini.api.execution.ExecutionProtocol.*;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.Optional;
import java.util.UUID;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class ExecutionRepository {
    private final JdbcTemplate jdbc;
    private final ObjectMapper json;

    public ExecutionRepository(JdbcTemplate jdbc, ObjectMapper json) {
        this.jdbc = jdbc;
        this.json = json;
    }

    public Optional<ClaimedReview> claimNext(OffsetDateTime claimedAt, String rule,
            String skill, String model) {
        var tickets = jdbc.query("""
                SELECT t.ticket_id FROM review_ticket t
                WHERE EXISTS (SELECT 1 FROM review_run r WHERE r.ticket_id = t.ticket_id
                    AND r.revision_id = t.current_revision_id AND r.status = 'QUEUED')
                ORDER BY t.created_at, t.ticket_id LIMIT 1 FOR UPDATE OF t SKIP LOCKED
                """, (rs, row) -> rs.getObject(1, UUID.class));
        if (tickets.isEmpty()) { return Optional.empty(); }
        var rows = jdbc.query("""
                SELECT r.run_id, r.ticket_id, r.revision_id, r.trace_id,
                       r.attempt_number, v.sql_text,
                       v.business_context, v.dialect, v.target_environment,
                       t.business_id, EXISTS (SELECT 1 FROM review_model_request m
                           WHERE m.run_id = r.run_id) AS use_model
                FROM review_run r
                JOIN review_ticket t ON t.ticket_id = r.ticket_id AND t.business_id = r.business_id
                JOIN review_revision v ON v.revision_id = r.revision_id
                    AND v.ticket_id = r.ticket_id AND v.business_id = r.business_id
                WHERE r.status = 'QUEUED' AND t.ticket_id = ? AND r.revision_id = t.current_revision_id
                ORDER BY r.created_at, r.run_id
                LIMIT 1
                FOR UPDATE OF r SKIP LOCKED
                """, (rs, row) -> candidate(rs), tickets.getFirst());
        return rows.stream().findFirst().map(candidate -> claim(candidate, claimedAt, rule, skill,
                candidate.useModel() ? model : "disabled"));
    }

    public boolean finish(ClaimedReview claim, CallResult result) {
        var input = claim.input();
        jdbc.query("SELECT ticket_id FROM review_ticket WHERE ticket_id = ? AND business_id = ? FOR UPDATE",
                (rs, row) -> rs.getObject(1, UUID.class), input.ticketId(), input.businessId());
        var completions = jdbc.query("""
                SELECT r.status, t.current_revision_id, r.attempt_token, r.lease_until,
                       a.finished_at
                FROM review_run r JOIN review_ticket t ON t.ticket_id = r.ticket_id
                JOIN review_attempt a ON a.run_id = r.run_id AND a.attempt_number = r.attempt_number
                WHERE r.run_id = ? AND r.business_id = ? AND r.ticket_id = ?
                    AND r.revision_id = ? AND r.trace_id = ? AND r.attempt_number = ?
                    AND r.attempt_token = ? AND a.attempt_token = ?
                FOR UPDATE OF r
                """, (rs, row) -> new CompletionState(rs.getString("status"),
                rs.getObject("current_revision_id", UUID.class), rs.getObject("attempt_token", UUID.class),
                rs.getObject("finished_at") != null, rs.getObject("lease_until", OffsetDateTime.class)),
                input.runId(), input.businessId(), input.ticketId(), input.revisionId(), input.traceId(),
                input.attemptNumber(), claim.token(), claim.token());
        if (completions.isEmpty()) { return false; }
        OffsetDateTime finishedAt = jdbc.queryForObject("SELECT clock_timestamp()", OffsetDateTime.class);
        CompletionState current = completions.getFirst();
        CompletionDecision decision = CompletionDecision.decide(current.status(), current.revision(),
                input.revisionId(), current.token(), claim.token(), current.finished(),
                current.leaseUntil().toInstant(), finishedAt.toInstant());
        String code = result.report() == null ? result.errorCode().name() : null;
        String state = result.report() == null ? "FAILED" : "SUCCEEDED";
        String report = serialize(result.report());
        if (decision == CompletionDecision.EXPIRED) {
            code = ErrorCode.LEASE_EXPIRED.name();
            state = "FAILED";
            report = null;
        }
        boolean unknown = decision == CompletionDecision.EXPIRED || result.outcomeUnknown();
        if (decision != CompletionDecision.RETAIN_ONLY) {
            jdbc.update("""
                UPDATE review_run r SET status = ?, error_code = ?,
                    outcome_unknown = ?, report_json = ?::jsonb, finished_at = ?
                WHERE r.run_id = ?
                """, state, code, unknown, report, finishedAt, input.runId());
        }
        jdbc.update("""
                UPDATE review_attempt SET
                    error_code = CASE WHEN finished_at IS NULL THEN ? ELSE error_code END,
                    outcome_unknown = CASE WHEN finished_at IS NULL THEN ? ELSE outcome_unknown END,
                    finished_at = COALESCE(finished_at, ?)
                WHERE run_id = ? AND attempt_number = ? AND attempt_token = ?
                """, code, unknown, finishedAt, input.runId(), input.attemptNumber(), claim.token());
        if (result.httpStatus() != null) {
            jdbc.update("""
                    UPDATE review_attempt SET response_received_at = ?, response_code = ?,
                        response_outcome_unknown = ?, response_http_status = ?, response_late = ?
                    WHERE run_id = ? AND attempt_number = ? AND attempt_token = ?
                        AND response_received_at IS NULL
                    """, finishedAt, result.errorCode() == null ? "SUCCEEDED" : result.errorCode().name(),
                    result.outcomeUnknown(), result.httpStatus(), decision != CompletionDecision.APPLY,
                    input.runId(), input.attemptNumber(), claim.token());
        }
        return decision == CompletionDecision.APPLY;
    }

    private String serialize(ReviewReport report) {
        if (report == null) { return null; }
        try {
            return json.writeValueAsString(report);
        } catch (JsonProcessingException exception) {
            throw new IllegalStateException("review report serialization failed", exception);
        }
    }

    public int expire(OffsetDateTime now) {
        int count = jdbc.update("""
                UPDATE review_run SET status = 'FAILED', error_code = 'LEASE_EXPIRED',
                    outcome_unknown = TRUE, finished_at = ?
                WHERE status = 'RUNNING' AND lease_until < ?
                """, now, now);
        jdbc.update("""
                UPDATE review_attempt a SET finished_at = ?, error_code = 'LEASE_EXPIRED',
                    outcome_unknown = TRUE
                FROM review_run r
                WHERE r.run_id = a.run_id AND r.attempt_number = a.attempt_number
                  AND r.status = 'FAILED' AND r.error_code = 'LEASE_EXPIRED'
                  AND a.finished_at IS NULL
                """, now);
        return count;
    }

    private QueueCandidate candidate(ResultSet rs) throws SQLException {
        return new QueueCandidate(rs.getObject("run_id", UUID.class),
                rs.getObject("ticket_id", UUID.class), rs.getObject("revision_id", UUID.class),
                rs.getObject("trace_id", UUID.class), rs.getInt("attempt_number"),
                rs.getString("business_id"), rs.getString("dialect"),
                rs.getString("target_environment"), rs.getString("sql_text"),
                rs.getString("business_context"), rs.getBoolean("use_model"));
    }

    private ClaimedReview claim(QueueCandidate candidate, OffsetDateTime claimedAt, String rule,
            String skill, String model) {
        OffsetDateTime deadline = claimedAt.plusSeconds("disabled".equals(model) ? 30 : 100);
        int attempt = candidate.attemptNumber() + 1;
        UUID token = UUID.randomUUID();
        UUID runId = candidate.runId();
        int updated = jdbc.update("""
                UPDATE review_run SET status = 'RUNNING', attempt_number = ?,
                    attempt_token = ?, lease_until = ?
                WHERE run_id = ? AND status = 'QUEUED'
                """, attempt, token, deadline, runId);
        if (updated != 1) { throw new IllegalStateException("review claim lost its queue lock"); }
        jdbc.update("""
                INSERT INTO review_attempt (run_id, attempt_number, attempt_token,
                    rule_version, skill_version, model_profile, deadline_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """, runId, attempt, token, rule, skill, model, deadline);
        ReviewInput input = new ReviewInput(runId, candidate.ticketId(), candidate.revisionId(),
                candidate.traceId(), attempt, token, candidate.businessId(), candidate.dialect(),
                candidate.targetEnvironment(), candidate.sqlText(), candidate.businessContext(),
                rule, skill, model, deadline);
        return new ClaimedReview(token, input);
    }

    private record QueueCandidate(UUID runId, UUID ticketId, UUID revisionId, UUID traceId,
            int attemptNumber, String businessId, String dialect, String targetEnvironment,
            String sqlText, String businessContext, boolean useModel) {}

    private record CompletionState(String status, UUID revision, UUID token, boolean finished,
            OffsetDateTime leaseUntil) {}
}
