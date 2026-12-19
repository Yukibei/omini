BEGIN;

CREATE TABLE review_ticket (
    ticket_id UUID PRIMARY KEY,
    business_id TEXT NOT NULL,
    submitter_id TEXT NOT NULL,
    submission_key VARCHAR(128) NOT NULL,
    submission_digest CHAR(64) NOT NULL,
    current_revision_id UUID NOT NULL,
    session_id UUID NOT NULL UNIQUE,
    conversation_id UUID NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (business_id, submitter_id, submission_key),
    UNIQUE (business_id, ticket_id)
);

CREATE TABLE review_revision (
    revision_id UUID PRIMARY KEY,
    business_id TEXT NOT NULL,
    ticket_id UUID NOT NULL,
    base_revision_id UUID,
    revision_number INTEGER NOT NULL CHECK (revision_number > 0),
    submission_key VARCHAR(128) NOT NULL,
    sql_text TEXT NOT NULL CHECK (length(btrim(sql_text)) > 0 AND length(sql_text) <= 100000),
    business_context TEXT NOT NULL CHECK (length(business_context) <= 4000),
    dialect TEXT NOT NULL DEFAULT 'tidb' CHECK (dialect = 'tidb'),
    target_environment TEXT NOT NULL DEFAULT 'isolated' CHECK (target_environment = 'isolated'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (ticket_id, submission_key),
    UNIQUE (ticket_id, revision_number),
    UNIQUE (business_id, ticket_id, revision_id),
    FOREIGN KEY (business_id, ticket_id) REFERENCES review_ticket (business_id, ticket_id),
    FOREIGN KEY (business_id, ticket_id, base_revision_id)
        REFERENCES review_revision (business_id, ticket_id, revision_id)
);

ALTER TABLE review_ticket ADD CONSTRAINT current_revision_belongs_to_ticket
    FOREIGN KEY (business_id, ticket_id, current_revision_id)
    REFERENCES review_revision (business_id, ticket_id, revision_id)
    DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE review_run (
    run_id UUID PRIMARY KEY,
    business_id TEXT NOT NULL,
    ticket_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    submission_key VARCHAR(128) NOT NULL,
    trace_id UUID NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'QUEUED'
        CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')),
    cancellation_reason TEXT CHECK (cancellation_reason IN ('USER_REQUEST', 'REVISION_REPLACED')),
    error_code TEXT,
    outcome_unknown BOOLEAN NOT NULL DEFAULT FALSE,
    report_json JSONB,
    attempt_number INTEGER NOT NULL DEFAULT 0 CHECK (attempt_number >= 0),
    attempt_token UUID,
    lease_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ,
    UNIQUE (ticket_id, submission_key),
    FOREIGN KEY (business_id, ticket_id, revision_id)
        REFERENCES review_revision (business_id, ticket_id, revision_id),
    CHECK ((status IN ('QUEUED', 'RUNNING')) = (finished_at IS NULL)),
    CHECK ((status = 'CANCELLED') = (cancellation_reason IS NOT NULL)),
    CHECK ((attempt_number = 0) = (attempt_token IS NULL)),
    CHECK ((attempt_token IS NULL) = (lease_until IS NULL)),
    CHECK (status <> 'RUNNING' OR attempt_token IS NOT NULL)
);

CREATE TABLE review_attempt (
    run_id UUID NOT NULL REFERENCES review_run (run_id),
    attempt_number INTEGER NOT NULL CHECK (attempt_number > 0),
    attempt_token UUID NOT NULL UNIQUE,
    rule_version TEXT NOT NULL,
    skill_version TEXT NOT NULL,
    model_profile TEXT NOT NULL,
    deadline_at TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ,
    error_code TEXT,
    outcome_unknown BOOLEAN NOT NULL DEFAULT FALSE,
    response_received_at TIMESTAMPTZ,
    response_code TEXT,
    response_outcome_unknown BOOLEAN,
    response_http_status INTEGER CHECK (response_http_status BETWEEN 100 AND 599),
    response_late BOOLEAN,
    PRIMARY KEY (run_id, attempt_number)
);

CREATE UNIQUE INDEX one_active_run_per_revision ON review_run (revision_id)
    WHERE status IN ('QUEUED', 'RUNNING');
CREATE INDEX ticket_business_history ON review_ticket (business_id, created_at DESC, ticket_id);
CREATE INDEX run_ticket_history ON review_run (business_id, ticket_id, created_at DESC, run_id);

COMMIT;
