package com.omini.api.execution;

import static com.omini.api.execution.ExecutionProtocol.*;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class ReviewExecutionService {
    private final ExecutionRepository repository;
    private final PythonReviewClient python;
    private final TransactionTemplate transactions;
    private final Clock clock;
    private final String ruleVersion;
    private final String skillVersion;
    private final String modelProfile;

    public ReviewExecutionService(ExecutionRepository repository, PythonReviewClient python,
            org.springframework.transaction.PlatformTransactionManager transactionManager,
            @Value("${omini.review.rule-version}") String ruleVersion,
            @Value("${omini.review.skill-version:sql-risk-review-v1}") String skillVersion,
            @Value("${omini.review.model-profile:disabled}") String modelProfile) {
        this.repository = repository;
        this.python = python;
        this.transactions = new TransactionTemplate(transactionManager);
        this.clock = Clock.systemUTC();
        this.ruleVersion = ruleVersion;
        this.skillVersion = skillVersion;
        this.modelProfile = modelProfile;
    }

    @Scheduled(fixedDelayString = "${omini.review.execution-delay-ms:1000}")
    public void executeOne() {
        OffsetDateTime claimedAt = now();
        Optional<ClaimedReview> claimed = transactions.execute(status ->
                repository.claimNext(claimedAt, ruleVersion, skillVersion, modelProfile));
        if (claimed.isEmpty()) { return; }
        ClaimedReview task = claimed.get();
        CallResult result = python.call(task.input());
        transactions.execute(status -> repository.finish(task, result));
    }

    @Scheduled(fixedDelayString = "${omini.review.lease-sweep-delay-ms:5000}")
    public void expireLeases() {
        transactions.execute(status -> repository.expire(now()));
    }

    private OffsetDateTime now() {
        return OffsetDateTime.ofInstant(clock.instant(), ZoneOffset.UTC);
    }
}
