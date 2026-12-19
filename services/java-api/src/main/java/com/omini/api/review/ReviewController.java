package com.omini.api.review;

import static com.omini.api.review.ReviewModels.*;
import java.util.List;
import java.util.UUID;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
public class ReviewController {
    private final ReviewService service;

    public ReviewController(ReviewService service) { this.service = service; }

    @ModelAttribute
    public void demoIdentity(HttpServletResponse response) {
        response.setHeader("X-Omini-Identity-Mode", "local-demo");
        response.setHeader("Cache-Control", "no-store");
    }

    @PostMapping("/review-tickets")
    public Ticket create(@RequestHeader("Idempotency-Key") String key,
                         @Valid @RequestBody CreateTicket input) {
        return service.create(key, input);
    }

    @GetMapping("/review-tickets")
    public List<Ticket> tickets(@RequestParam(defaultValue = "20") @Min(1) @Max(100) int limit,
                                @RequestParam(defaultValue = "0") @Min(0) int offset) {
        return service.tickets(limit, offset);
    }

    @GetMapping("/review-tickets/{ticketId}")
    public Ticket ticket(@PathVariable UUID ticketId) { return service.ticket(ticketId); }

    @PostMapping("/review-tickets/{ticketId}/revisions")
    public Revision revise(@PathVariable UUID ticketId, @RequestHeader("Idempotency-Key") String key,
                           @Valid @RequestBody ReviseTicket input) {
        return service.revise(ticketId, key, input);
    }

    @GetMapping("/review-tickets/{ticketId}/revisions")
    public List<Revision> revisions(@PathVariable UUID ticketId,
                                    @RequestParam(defaultValue = "20") @Min(1) @Max(100) int limit,
                                    @RequestParam(defaultValue = "0") @Min(0) int offset) {
        return service.revisions(ticketId, limit, offset);
    }

    @GetMapping("/review-tickets/{ticketId}/revisions/{revisionId}")
    public Revision revision(@PathVariable UUID ticketId, @PathVariable UUID revisionId) {
        return service.revision(ticketId, revisionId);
    }

    @PostMapping("/review-tickets/{ticketId}/runs")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public Run start(@PathVariable UUID ticketId, @RequestHeader("Idempotency-Key") String key,
                     @Valid @RequestBody StartRun input) {
        return service.start(ticketId, key, input);
    }

    @GetMapping("/review-tickets/{ticketId}/runs")
    public List<Run> runs(@PathVariable UUID ticketId,
                          @RequestParam(defaultValue = "20") @Min(1) @Max(100) int limit,
                          @RequestParam(defaultValue = "0") @Min(0) int offset) {
        return service.runs(ticketId, limit, offset);
    }

    @GetMapping("/review-runs/{runId}")
    public Run run(@PathVariable UUID runId) { return service.run(runId); }

    @PostMapping("/review-runs/{runId}/labels")
    public HumanLabel label(@PathVariable UUID runId, @RequestHeader("Idempotency-Key") String key,
                            @Valid @RequestBody LabelInput input) {
        return service.label(runId, key, input);
    }

    @GetMapping("/review-runs/{runId}/labels")
    public List<HumanLabel> labels(@PathVariable UUID runId,
                                   @RequestParam(defaultValue = "20") @Min(1) @Max(100) int limit,
                                   @RequestParam(defaultValue = "0") @Min(0) int offset) {
        return service.labels(runId, limit, offset);
    }

    @GetMapping("/review-templates")
    public List<TemplateSummary> templates(@RequestParam(defaultValue = "20") @Min(1) @Max(100) int limit,
                                            @RequestParam(defaultValue = "0") @Min(0) int offset) {
        return service.templates(limit, offset);
    }

    @PostMapping("/review-runs/{runId}/cancel")
    public Run cancel(@PathVariable UUID runId) { return service.cancel(runId); }
}
