package com.omini.api.execution;

import java.time.Instant;
import java.util.UUID;

public enum CompletionDecision {
    APPLY, EXPIRED, RETAIN_ONLY;

    public static CompletionDecision decide(String status, UUID currentRevision, UUID resultRevision,
                                             UUID activeToken, UUID resultToken, boolean attemptFinished,
                                             Instant leaseUntil, Instant now) {
        if (!"RUNNING".equals(status) || !resultRevision.equals(currentRevision)
                || !resultToken.equals(activeToken) || attemptFinished) {
            return RETAIN_ONLY;
        }
        return now.isBefore(leaseUntil) ? APPLY : EXPIRED;
    }
}
