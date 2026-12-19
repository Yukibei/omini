package com.omini.api.review;

import static com.omini.api.review.ReviewModels.*;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class RunRepository {
    private final JdbcTemplate jdbc;

    public RunRepository(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    public void insert(String business, UUID ticketId, UUID revisionId, UUID runId, String key, boolean useModel) {
        jdbc.update("""
                INSERT INTO review_run (run_id, business_id, ticket_id, revision_id, submission_key, trace_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """, runId, business, ticketId, revisionId, key, UUID.randomUUID());
        if (useModel) {
            jdbc.update("INSERT INTO review_model_request (run_id) VALUES (?)", runId);
        }
    }

    public boolean modelRequested(UUID runId) {
        return Boolean.TRUE.equals(jdbc.queryForObject(
                "SELECT EXISTS (SELECT 1 FROM review_model_request WHERE run_id = ?)", Boolean.class, runId));
    }

    public Run get(String business, UUID runId) {
        return jdbc.query("SELECT * FROM review_run WHERE business_id = ? AND run_id = ?",
                (rs, row) -> run(rs), business, runId).stream()
                .findFirst().orElseThrow(ReviewException::notFound);
    }

    public Optional<Run> forKey(String business, UUID ticketId, String key) {
        return jdbc.query("""
                SELECT * FROM review_run WHERE business_id = ? AND ticket_id = ? AND submission_key = ?
                """, (rs, row) -> run(rs), business, ticketId, key).stream().findFirst();
    }

    public boolean hasActiveRun(String business, UUID revisionId) {
        return !jdbc.query("""
                SELECT run_id FROM review_run
                WHERE business_id = ? AND revision_id = ? AND status IN ('QUEUED', 'RUNNING')
                """, (rs, row) -> rs.getObject("run_id", UUID.class), business, revisionId).isEmpty();
    }

    public List<Run> list(String business, UUID ticketId, int limit, int offset) {
        return jdbc.query("""
                SELECT * FROM review_run WHERE business_id = ? AND ticket_id = ?
                ORDER BY created_at DESC, run_id LIMIT ? OFFSET ?
                """, (rs, row) -> run(rs), business, ticketId, limit, offset);
    }

    public void cancelRevision(String business, UUID revisionId) {
        jdbc.update("""
                UPDATE review_run SET status = 'CANCELLED', cancellation_reason = 'REVISION_REPLACED',
                    finished_at = CURRENT_TIMESTAMP
                WHERE business_id = ? AND revision_id = ? AND status IN ('QUEUED', 'RUNNING')
                """, business, revisionId);
    }

    public void cancel(String business, UUID runId) {
        jdbc.update("""
                UPDATE review_run SET status = 'CANCELLED', cancellation_reason = 'USER_REQUEST',
                    finished_at = CURRENT_TIMESTAMP
                WHERE business_id = ? AND run_id = ? AND status IN ('QUEUED', 'RUNNING')
                """, business, runId);
    }

    private static Run run(ResultSet rs) throws SQLException {
        String reason = rs.getString("cancellation_reason");
        return new Run(rs.getObject("run_id", UUID.class), rs.getObject("ticket_id", UUID.class),
                rs.getObject("revision_id", UUID.class), rs.getObject("trace_id", UUID.class),
                RunStatus.valueOf(rs.getString("status")),
                reason == null ? null : CancellationReason.valueOf(reason),
                rs.getString("error_code"), rs.getBoolean("outcome_unknown"), rs.getInt("attempt_number"),
                rs.getString("report_json"),
                rs.getObject("created_at", OffsetDateTime.class), rs.getObject("finished_at", OffsetDateTime.class));
    }
}
