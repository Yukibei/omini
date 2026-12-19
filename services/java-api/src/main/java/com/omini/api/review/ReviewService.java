package com.omini.api.review;

import static com.omini.api.review.ReviewModels.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Objects;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ReviewService {
    private static final String BUSINESS = "demo";
    private static final String ACTOR = "local-demo";
    private final TicketRepository tickets;
    private final RunRepository runs;

    private final LabelRepository labels;

    public ReviewService(TicketRepository tickets, RunRepository runs, LabelRepository labels) {
        this.labels = labels;
        this.tickets = tickets;
        this.runs = runs;
    }

    @Transactional
    public Ticket create(String key, CreateTicket input) {
        validateKey(key);
        String digest = digest(input);
        UUID ticketId = UUID.randomUUID();
        UUID revisionId = UUID.randomUUID();
        if (tickets.insert(BUSINESS, ACTOR, key, digest, ticketId, revisionId)) {
            tickets.insertRevision(BUSINESS, ticketId, revisionId, null, 1, key,
                    input.sqlText(), input.businessContext());
            return tickets.get(BUSINESS, ticketId);
        }
        var existing = tickets.submission(BUSINESS, ACTOR, key);
        if (!existing.digest().equals(digest)) {
            throw keyConflict();
        }
        return tickets.get(BUSINESS, existing.ticketId());
    }

    @Transactional(readOnly = true)
    public Ticket ticket(UUID ticketId) { return tickets.get(BUSINESS, ticketId); }

    @Transactional(readOnly = true)
    public List<Ticket> tickets(int limit, int offset) { return tickets.list(BUSINESS, limit, offset); }

    @Transactional(readOnly = true)
    public Revision revision(UUID ticketId, UUID revisionId) {
        return tickets.revision(BUSINESS, ticketId, revisionId);
    }

    @Transactional(readOnly = true)
    public List<Revision> revisions(UUID ticketId, int limit, int offset) {
        tickets.get(BUSINESS, ticketId);
        return tickets.revisions(BUSINESS, ticketId, limit, offset);
    }

    @Transactional
    public Revision revise(UUID ticketId, String key, ReviseTicket input) {
        validateKey(key);
        Ticket ticket = tickets.lock(BUSINESS, ticketId);
        var replay = tickets.revisionForKey(BUSINESS, ticketId, key);
        if (replay.isPresent()) {
            Revision existing = replay.get();
            if (!Objects.equals(existing.baseRevisionId(), input.expectedRevisionId())
                    || !existing.sqlText().equals(input.sqlText())
                    || !existing.businessContext().equals(input.businessContext())) {
                throw keyConflict();
            }
            return existing;
        }
        requireCurrentRevision(ticket, input.expectedRevisionId());
        Revision current = tickets.revision(BUSINESS, ticketId, ticket.currentRevisionId());
        UUID revisionId = UUID.randomUUID();
        tickets.insertRevision(BUSINESS, ticketId, revisionId, current.revisionId(),
                current.revisionNumber() + 1, key, input.sqlText(), input.businessContext());
        runs.cancelRevision(BUSINESS, current.revisionId());
        tickets.setCurrentRevision(BUSINESS, ticketId, revisionId);
        return tickets.revision(BUSINESS, ticketId, revisionId);
    }

    @Transactional
    public Run start(UUID ticketId, String key, StartRun input) {
        validateKey(key);
        Ticket ticket = tickets.lock(BUSINESS, ticketId);
        var replay = runs.forKey(BUSINESS, ticketId, key);
        if (replay.isPresent()) {
            if (!replay.get().revisionId().equals(input.revisionId())
                    || runs.modelRequested(replay.get().runId()) != input.useModel()) {
                throw keyConflict();
            }
            return replay.get();
        }
        requireCurrentRevision(ticket, input.revisionId());
        if (runs.hasActiveRun(BUSINESS, input.revisionId())) {
            throw ReviewException.conflict("ACTIVE_RUN_EXISTS", "当前版本已有待执行或执行中的评审");
        }
        UUID runId = UUID.randomUUID();
        runs.insert(BUSINESS, ticketId, input.revisionId(), runId, key, input.useModel());
        return runs.get(BUSINESS, runId);
    }

    @Transactional(readOnly = true)
    public Run run(UUID runId) { return runs.get(BUSINESS, runId); }

    @Transactional(readOnly = true)
    public List<Run> runs(UUID ticketId, int limit, int offset) {
        tickets.get(BUSINESS, ticketId);
        return runs.list(BUSINESS, ticketId, limit, offset);
    }

    @Transactional
    public Run cancel(UUID runId) {
        Run existing = runs.get(BUSINESS, runId);
        tickets.lock(BUSINESS, existing.ticketId());
        Run current = runs.get(BUSINESS, runId);
        if (current.status() == RunStatus.CANCELLED) { return current; }
        if (current.status() != RunStatus.QUEUED && current.status() != RunStatus.RUNNING) {
            throw ReviewException.conflict("RUN_ALREADY_FINISHED", "已完成的评审不能取消");
        }
        runs.cancel(BUSINESS, runId);
        return runs.get(BUSINESS, runId);
    }

    @Transactional
    public HumanLabel label(UUID runId, String key, LabelInput input) {
        validateKey(key);
        Run run = runs.get(BUSINESS, runId);
        if (run.status() != RunStatus.SUCCEEDED) {
            throw ReviewException.conflict("REPORT_UNAVAILABLE", "仅可复核已生成报告的评审");
        }
        Ticket ticket = tickets.lock(BUSINESS, run.ticketId());
        var existing = labels.forKey(runId, ACTOR, key);
        if (existing.isPresent()) {
            HumanLabel previous = existing.get();
            if (previous.riskLevel() != input.riskLevel() || !previous.reason().equals(input.reason())) {
                throw keyConflict();
            }
            return previous;
        }
        requireCurrentRevision(ticket, run.revisionId());
        return labels.append(runId, ACTOR, key, input);
    }

    @Transactional(readOnly = true)
    public List<HumanLabel> labels(UUID runId, int limit, int offset) {
        runs.get(BUSINESS, runId);
        return labels.history(BUSINESS, runId, limit, offset);
    }

    @Transactional(readOnly = true)
    public List<TemplateSummary> templates(int limit, int offset) {
        return labels.templates(BUSINESS, limit, offset);
    }

    private static void requireCurrentRevision(Ticket ticket, UUID revisionId) {
        if (!ticket.currentRevisionId().equals(revisionId)) {
            throw ReviewException.conflict("STALE_REVISION", "工单版本已更新，请重新读取当前版本");
        }
    }

    private static void validateKey(String key) {
        if (key == null || !key.matches("[!-~]{1,128}")) { throw ReviewException.invalidKey(); }
    }

    private static ReviewException keyConflict() {
        return ReviewException.conflict("IDEMPOTENCY_CONFLICT", "同一幂等键不能用于不同内容");
    }

    private static String digest(CreateTicket input) {
        try {
            MessageDigest hash = MessageDigest.getInstance("SHA-256");
            for (String field : List.of(input.sqlText(), input.businessContext())) {
                byte[] value = field.getBytes(StandardCharsets.UTF_8);
                hash.update(ByteBuffer.allocate(Integer.BYTES).putInt(value.length).array());
                hash.update(value);
            }
            return HexFormat.of().formatHex(hash.digest());
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException("SHA-256 unavailable", exception);
        }
    }
}
