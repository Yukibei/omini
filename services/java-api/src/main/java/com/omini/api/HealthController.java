package com.omini.api;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class HealthController {
    @GetMapping("/health")
    public HealthResponse health() {
        return new HealthResponse("java-api", "ok", OffsetDateTime.now(ZoneOffset.UTC));
    }

    public record HealthResponse(String service, String status, OffsetDateTime checkedAt) {
    }
}
