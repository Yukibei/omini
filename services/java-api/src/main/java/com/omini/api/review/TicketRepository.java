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
public class TicketRepository {
    private final JdbcTemplate jdbc;

    public TicketRepository(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    public boolean insert(String business, String actor, String key, String digest,
                          UUID ticketId, UUID revisionId) {
        return jdbc.update("""
                INSERT INTO review_ticket
                    (ticket_id, business_id, submitter_id, submission_key, submission_digest,
                     current_revision_id, session_id, conversation_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (business_id, submitter_id, submission_key) DO NOTHING
                """, ticketId, business, actor, key, digest, revisionId,
                UUID.randomUUID(), UUID.randomUUID()) == 1;
    }

    public record Submission(UUID ticketId, String digest) {}

    public Submission submission(String business, String actor, String key) {
        return jdbc.query("""
                SELECT ticket_id, submission_digest FROM review_ticket
                WHERE business_id = ? AND submitter_id = ? AND submission_key = ?
                """, (rs, row) -> new Submission(rs.getObject("ticket_id", UUID.class),
                rs.getString("submission_digest")), business, actor, key).stream()
                .findFirst().orElseThrow(ReviewException::notFound);
    }

    public Ticket get(String business, UUID ticketId) {
        return jdbc.query("SELECT * FROM review_ticket WHERE business_id = ? AND ticket_id = ?",
                (rs, row) -> ticket(rs), business, ticketId).stream()
                .findFirst().orElseThrow(ReviewException::notFound);
    }

    public Ticket lock(String business, UUID ticketId) {
        return jdbc.query("""
                SELECT * FROM review_ticket WHERE business_id = ? AND ticket_id = ? FOR UPDATE
                """, (rs, row) -> ticket(rs), business, ticketId).stream()
                .findFirst().orElseThrow(ReviewException::notFound);
    }

    public List<Ticket> list(String business, int limit, int offset) {
        return jdbc.query("""
                SELECT * FROM review_ticket WHERE business_id = ?
                ORDER BY created_at DESC, ticket_id LIMIT ? OFFSET ?
                """, (rs, row) -> ticket(rs), business, limit, offset);
    }

    public void insertRevision(String business, UUID ticketId, UUID revisionId, UUID baseId,
                               int number, String key, String sql, String context) {
        jdbc.update("""
                INSERT INTO review_revision
                    (revision_id, business_id, ticket_id, base_revision_id, revision_number,
                     submission_key, sql_text, business_context)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, revisionId, business, ticketId, baseId, number, key, sql, context);
    }

    public Optional<Revision> revisionForKey(String business, UUID ticketId, String key) {
        return jdbc.query("""
                SELECT * FROM review_revision
                WHERE business_id = ? AND ticket_id = ? AND submission_key = ?
                """, (rs, row) -> revision(rs), business, ticketId, key).stream().findFirst();
    }

    public Revision revision(String business, UUID ticketId, UUID revisionId) {
        return jdbc.query("""
                SELECT * FROM review_revision
                WHERE business_id = ? AND ticket_id = ? AND revision_id = ?
                """, (rs, row) -> revision(rs), business, ticketId, revisionId).stream()
                .findFirst().orElseThrow(ReviewException::notFound);
    }

    public List<Revision> revisions(String business, UUID ticketId, int limit, int offset) {
        return jdbc.query("""
                SELECT * FROM review_revision WHERE business_id = ? AND ticket_id = ?
                ORDER BY revision_number DESC LIMIT ? OFFSET ?
                """, (rs, row) -> revision(rs), business, ticketId, limit, offset);
    }

    public void setCurrentRevision(String business, UUID ticketId, UUID revisionId) {
        jdbc.update("UPDATE review_ticket SET current_revision_id = ? WHERE business_id = ? AND ticket_id = ?",
                revisionId, business, ticketId);
    }

    private static Ticket ticket(ResultSet rs) throws SQLException {
        return new Ticket(rs.getObject("ticket_id", UUID.class), rs.getString("business_id"),
                rs.getString("submitter_id"), rs.getObject("current_revision_id", UUID.class),
                rs.getObject("session_id", UUID.class), rs.getObject("conversation_id", UUID.class),
                rs.getObject("created_at", OffsetDateTime.class));
    }

    private static Revision revision(ResultSet rs) throws SQLException {
        return new Revision(rs.getObject("revision_id", UUID.class), rs.getObject("ticket_id", UUID.class),
                rs.getObject("base_revision_id", UUID.class), rs.getInt("revision_number"),
                rs.getString("sql_text"), rs.getString("business_context"), rs.getString("dialect"),
                rs.getString("target_environment"), rs.getObject("created_at", OffsetDateTime.class));
    }
}
