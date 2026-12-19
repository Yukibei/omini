package com.omini.api.execution;

import static com.omini.api.execution.ExecutionProtocol.*;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Validator;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

public class PythonReviewClient {
    private final HttpClient http;
    private final ObjectMapper json;
    private final URI endpoint;
    private final Clock clock;
    private final Validator validator;

    public PythonReviewClient(HttpClient http, ObjectMapper json, URI endpoint, Clock clock, Validator validator) {
        this.http = http;
        this.json = json.copy().enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
                .enable(DeserializationFeature.FAIL_ON_MISSING_CREATOR_PROPERTIES)
                .enable(DeserializationFeature.FAIL_ON_NULL_FOR_PRIMITIVES);
        this.endpoint = endpoint;
        this.clock = clock;
        this.validator = validator;
    }

    public CallResult call(ReviewInput input) {
        Duration remaining = Duration.between(clock.instant(), input.deadlineAt().toInstant());
        if (remaining.isNegative() || remaining.isZero()) {
            return new CallResult(ErrorCode.DEADLINE_EXCEEDED, false, null);
        }
        Duration requestTimeout = remaining.compareTo(Duration.ofSeconds(2)) > 0
                ? remaining.minusSeconds(2) : remaining;
        final String body;
        try {
            body = json.writeValueAsString(input);
        } catch (JsonProcessingException exception) {
            return new CallResult(ErrorCode.INVALID_REQUEST, false, null);
        }
        HttpRequest request = HttpRequest.newBuilder(endpoint)
                .timeout(requestTimeout)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body)).build();
        var pending = http.sendAsync(request, info -> new BoundedBodySubscriber());
        try {
            long timeout = Math.max(1, requestTimeout.toMillis());
            HttpResponse<byte[]> response = pending.get(timeout, TimeUnit.MILLISECONDS);
            return interpret(input, response.statusCode(), response.body());
        } catch (TimeoutException exception) {
            pending.cancel(true);
            return new CallResult(ErrorCode.DEADLINE_EXCEEDED, true, null);
        } catch (InterruptedException exception) {
            pending.cancel(true);
            Thread.currentThread().interrupt();
            return new CallResult(ErrorCode.INTERRUPTED, true, null);
        } catch (ExecutionException exception) {
            for (Throwable cause = exception; cause != null; cause = cause.getCause()) {
                if (cause instanceof java.net.http.HttpTimeoutException) {
                    return new CallResult(ErrorCode.DEADLINE_EXCEEDED, true, null);
                }
                if (cause instanceof BoundedBodySubscriber.BodyTooLarge) {
                    return new CallResult(ErrorCode.INVALID_RESPONSE, true, null);
                }
            }
            return new CallResult(ErrorCode.TRANSPORT_ERROR, true, null);
        }
    }

    private CallResult interpret(ReviewInput input, int status, byte[] bytes) {
        if (status == 429 || status == 503) {
            return new CallResult(ErrorCode.HTTP_UNAVAILABLE, true, status);
        }
        if (bytes == null || bytes.length > 1024 * 1024) {
            return new CallResult(ErrorCode.INVALID_RESPONSE, true, status);
        }
        String body = new String(bytes, StandardCharsets.UTF_8);
        try {
            if (status == 422) {
                InputError error = json.readValue(body, InputError.class);
                if (error != null && "INVALID_REQUEST".equals(error.code())) {
                    return new CallResult(ErrorCode.INVALID_REQUEST, false, status);
                }
            }
            if (status == 501 || status == 408 || status == 400 || status == 409) {
                Rejection rejection = json.readValue(body, Rejection.class);
                if (rejection == null || rejection.errorCode() == null) {
                    return new CallResult(ErrorCode.INVALID_RESPONSE, true, status);
                }
                if (!rejection.matches(input)) {
                    return new CallResult(ErrorCode.IDENTITY_MISMATCH, true, status);
                }
                boolean expected = switch (status) {
                    case 501 -> rejection.errorCode() == ErrorCode.PARSER_NOT_READY;
                    case 408 -> rejection.errorCode() == ErrorCode.DEADLINE_EXCEEDED;
                    case 409 -> rejection.errorCode() == ErrorCode.ATTEMPT_CONFLICT;
                    default -> java.util.Set.of(ErrorCode.SQL_PARSE_ERROR, ErrorCode.STATEMENT_LIMIT,
                            ErrorCode.PARSER_ERROR, ErrorCode.PARSER_OUTPUT_LIMIT,
                            ErrorCode.UNSUPPORTED_CONFIGURATION).contains(rejection.errorCode());
                };
                if ("REJECTED".equals(rejection.status()) && rejection.errorCode() != null && expected) {
                    return new CallResult(rejection.errorCode(), false, status);
                }
            }
            if (status == 200) {
                ReviewReport report = json.readValue(body, ReviewReport.class);
                if (report == null || !report.matches(input)) {
                    return new CallResult(ErrorCode.IDENTITY_MISMATCH, true, status);
                }
                if (!validator.validate(report).isEmpty() || !validEvidence(report)) {
                    return new CallResult(ErrorCode.INVALID_RESPONSE, true, status);
                }
                return new CallResult(null, false, status, report);
            }
        } catch (JsonProcessingException exception) {
            return new CallResult(ErrorCode.INVALID_RESPONSE, true, status);
        }
        return new CallResult(ErrorCode.INVALID_RESPONSE, true, status);
    }

    private static boolean validEvidence(ReviewReport report) {
        for (int i = 0; i < report.statements().size(); i++) {
            if (report.statements().get(i).index() != i + 1) { return false; }
        }
        boolean modelSucceeded = "SUCCEEDED".equals(report.modelStatus());
        return report.findings().stream().allMatch(f -> f.statementIndex() <= report.statements().size())
                && ("UNKNOWN".equals(report.riskLevel()) == (report.riskScore() == null))
                && modelSucceeded == "AGENT".equals(report.analysisMode())
                && report.degraded() == !modelSucceeded
                && (!"disabled".equals(report.modelProfile()) || !modelSucceeded);
    }
}
