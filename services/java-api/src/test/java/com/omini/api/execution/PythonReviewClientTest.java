package com.omini.api.execution;

import static com.omini.api.execution.ExecutionProtocol.*;
import static org.junit.jupiter.api.Assertions.*;
import com.sun.net.httpserver.HttpServer;
import jakarta.validation.Validation;
import jakarta.validation.ValidatorFactory;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.converter.json.Jackson2ObjectMapperBuilder;

class PythonReviewClientTest {
    private HttpServer server;
    private HttpClient http;
    private ValidatorFactory validation;
    private PythonReviewClient client;
    private final UUID id = UUID.fromString("11111111-1111-4111-8111-111111111111");

    @BeforeEach void start() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.start();
        http = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).build();
        validation = Validation.buildDefaultValidatorFactory();
        client = new PythonReviewClient(http, Jackson2ObjectMapperBuilder.json().build(),
                URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/review"),
                Clock.systemUTC(), validation.getValidator());
    }

    @AfterEach void stop() {
        server.stop(0);
        http.close();
        validation.close();
    }

    private ReviewInput input(long seconds) {
        return new ReviewInput(id, id, id, id, 1, id, "demo", "tidb", "isolated", "SELECT 1", "",
                "rules_05", "sql-risk-review-v1", "disabled", OffsetDateTime.now(ZoneOffset.UTC).plusSeconds(seconds));
    }

    private void respond(String body, long delayMillis) {
        server.createContext("/review", exchange -> {
            exchange.getRequestBody().readAllBytes();
            try { Thread.sleep(delayMillis); }
            catch (InterruptedException exception) { Thread.currentThread().interrupt(); }
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            try {
                exchange.sendResponseHeaders(200, bytes.length);
                exchange.getResponseBody().write(bytes);
            } finally { exchange.close(); }
        });
    }

    @Test void acceptsUnknownRiskWithExplicitLimitations() {
        respond(report(), 0);
        var result = client.call(input(30));
        assertNotNull(result.report());
        assertNull(result.errorCode());
        assertNull(result.report().riskScore());
    }

    @Test void rejectsHttp200WithoutEvidence() {
        respond("{}", 0);
        assertEquals(ErrorCode.INVALID_RESPONSE, client.call(input(30)).errorCode());
    }

    @Test void rejectsMissingDegradationFlag() {
        respond(report().replace("\"degraded\":true,", ""), 0);
        assertEquals(ErrorCode.INVALID_RESPONSE, client.call(input(30)).errorCode());
    }

    @Test void rejectsContradictoryModelStatus() {
        respond(report().replace("\"analysis_mode\":\"RULES_ONLY\"", "\"analysis_mode\":\"AGENT\""), 0);
        assertEquals(ErrorCode.INVALID_RESPONSE, client.call(input(30)).errorCode());
    }

    @Test void rejectsRiskOutsideContract() {
        respond(report().replace("\"risk_score\":null", "\"risk_score\":11"), 0);
        assertEquals(ErrorCode.INVALID_RESPONSE, client.call(input(30)).errorCode());
    }

    @Test void rejectsOversizedResponseBeforeUnboundedBuffering() {
        respond("x".repeat(1024 * 1024 + 1), 0);
        assertEquals(ErrorCode.INVALID_RESPONSE, client.call(input(30)).errorCode());
    }

    @Test void responseMustArriveBeforeDeadline() {
        respond(report(), 1500);
        var result = client.call(input(1));
        assertEquals(ErrorCode.DEADLINE_EXCEEDED, result.errorCode());
        assertTrue(result.outcomeUnknown());
    }

    @Test void expiredOrCancelledAttemptCannotApply() {
        var now = Clock.systemUTC().instant();
        assertEquals(CompletionDecision.EXPIRED, CompletionDecision.decide("RUNNING", id, id,
                id, id, false, now, now));
        assertEquals(CompletionDecision.RETAIN_ONLY, CompletionDecision.decide("CANCELLED", id, id,
                id, id, false, now.plusSeconds(30), now));
        assertEquals(CompletionDecision.RETAIN_ONLY, CompletionDecision.decide("RUNNING", UUID.randomUUID(), id,
                id, id, false, now.plusSeconds(30), now));
    }

    private String report() {
        return """
                {"run_id":"%1$s","revision_id":"%1$s","trace_id":"%1$s",
                 "attempt_number":1,"attempt_token":"%1$s","status":"SUCCEEDED",
                 "parser_version":"v1","normalization_version":"n1",
                 "normalized_sql":"select ?","template_fingerprint":"%2$s",
                 "risk_score":null,"risk_level":"UNKNOWN","needs_human_review":true,
                 "summary":"Rules only","uncertainties":["Rule coverage is limited."],
                 "recommendations":["Review the target environment and rollback plan."],
                 "findings":[],"tool_trace":[],"rule_version":"rules_05",
                 "skill_version":"sql-risk-review-v1","model_profile":"disabled",
                 "model_name":"not-configured","analysis_mode":"RULES_ONLY",
                 "degraded":true,"model_status":"NOT_CONFIGURED",
                 "explain_status":"NOT_CONFIGURED","warning_count":0,
                 "statements":[{"index":1,"kind":"SELECT","has_where":false,"feature":"NONE","tables":[],
                     "normalized_sql":"select ?","template_fingerprint":"%2$s"}]}
                """.formatted(id, "a".repeat(64));
    }
}
