CREATE TABLE review_model_request (
    run_id UUID PRIMARY KEY REFERENCES review_run (run_id),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
