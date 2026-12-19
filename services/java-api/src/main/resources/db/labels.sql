CREATE TABLE review_label (
    label_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES review_run (run_id),
    reviewer_id TEXT NOT NULL,
    submission_key VARCHAR(128) NOT NULL,
    risk_level TEXT NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL', 'UNKNOWN')),
    reason TEXT NOT NULL CHECK (length(btrim(reason)) BETWEEN 1 AND 2000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (run_id, reviewer_id, submission_key)
);
CREATE INDEX label_history ON review_label(run_id, label_id DESC);
