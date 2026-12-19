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
public class LabelRepository {
    private final JdbcTemplate jdbc;

    public LabelRepository(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    public Optional<HumanLabel> forKey(UUID runId, String actor, String key) {
        return jdbc.query("""
                SELECT * FROM review_label
                WHERE run_id = ? AND reviewer_id = ? AND submission_key = ?
                """, this::read, runId, actor, key).stream().findFirst();
    }

    public HumanLabel append(UUID runId, String actor, String key, LabelInput input) {
        return jdbc.queryForObject("""
                INSERT INTO review_label(run_id, reviewer_id, submission_key, risk_level, reason)
                VALUES (?, ?, ?, ?, ?) RETURNING *
                """, this::read, runId, actor, key, input.riskLevel().name(), input.reason());
    }

    public List<HumanLabel> history(String business, UUID runId, int limit, int offset) {
        return jdbc.query("""
                SELECT l.* FROM review_label l JOIN review_run r USING (run_id)
                WHERE r.business_id = ? AND l.run_id = ?
                ORDER BY l.label_id DESC LIMIT ? OFFSET ?
                """, this::read, business, runId, limit, offset);
    }

    public List<TemplateSummary> templates(String business, int limit, int offset) {
        return jdbc.query("""
                SELECT report_json->>'template_fingerprint' AS fingerprint,
                       report_json->>'rule_version', report_json->>'skill_version',
                       report_json->>'model_profile', report_json->>'model_name',
                       count(*),
                       count(*) FILTER (WHERE report_json->>'risk_level' IN ('HIGH', 'CRITICAL')),
                       count(h.risk_level),
                       count(*) FILTER (WHERE h.risk_level <> report_json->>'risk_level')
                FROM review_run r
                LEFT JOIN LATERAL (
                    SELECT risk_level FROM review_label WHERE run_id = r.run_id
                    ORDER BY label_id DESC LIMIT 1
                ) h ON true
                WHERE r.business_id = ? AND r.status = 'SUCCEEDED'
                GROUP BY 1,2,3,4,5 ORDER BY 6 DESC,1,2,3,4,5 LIMIT ? OFFSET ?
                """, (rs, row) -> new TemplateSummary(rs.getString(1), rs.getString(2),
                    rs.getString(3), rs.getString(4), rs.getString(5), rs.getLong(6),
                    rs.getLong(7), rs.getLong(8), rs.getLong(9)), business, limit, offset);
    }

    private HumanLabel read(ResultSet rs, int row) throws SQLException {
        return new HumanLabel(rs.getLong("label_id"), rs.getObject("run_id", UUID.class),
                rs.getString("reviewer_id"), RiskLevel.valueOf(rs.getString("risk_level")),
                rs.getString("reason"), rs.getObject("created_at", OffsetDateTime.class));
    }
}
