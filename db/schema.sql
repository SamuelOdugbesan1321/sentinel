-- Sentinel database schema (Project Status Update 2)
BEGIN;

CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TYPE model_kind       AS ENUM ('credit', 'fraud');
CREATE TYPE ingest_source    AS ENUM ('api', 'csv', 'json', 'sim');
CREATE TYPE metric_kind      AS ENUM ('psi', 'ks', 'dpd', 'eod');
CREATE TYPE rule_comparator  AS ENUM ('gt', 'gte', 'lt', 'lte');
CREATE TYPE severity_level   AS ENUM ('info', 'warning', 'critical');
CREATE TYPE alert_state      AS ENUM ('open', 'acknowledged', 'resolved');
CREATE TYPE audit_entry_kind AS ENUM ('decision', 'metric', 'alert', 'rule_change');

CREATE TABLE model_registry (
    model_id        TEXT PRIMARY KEY,
    display_name    TEXT        NOT NULL,
    model_type      model_kind  NOT NULL,
    version         TEXT        NOT NULL DEFAULT '1',
    baseline_window JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ingest_batches (
    batch_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_id     TEXT          NOT NULL REFERENCES model_registry(model_id),
    source_type  ingest_source NOT NULL,
    record_count INTEGER       NOT NULL DEFAULT 0,
    received_at  TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- decision_records and metric_snapshots are time-series hypertables.
-- Their primary keys include the partitioning column (TimescaleDB rule).
CREATE TABLE decision_records (
    decision_id      UUID        NOT NULL DEFAULT gen_random_uuid(),
    model_id         TEXT        NOT NULL REFERENCES model_registry(model_id),
    batch_id         UUID                 REFERENCES ingest_batches(batch_id),
    decided_at       TIMESTAMPTZ NOT NULL,
    features         JSONB       NOT NULL,
    prediction_score DOUBLE PRECISION NOT NULL CHECK (prediction_score BETWEEN 0 AND 1),
    decision_outcome SMALLINT    NOT NULL CHECK (decision_outcome IN (0, 1)),
    true_label       SMALLINT             CHECK (true_label IN (0, 1)),
    protected_attrs  JSONB,
    record_hash      CHAR(64)    NOT NULL,
    PRIMARY KEY (decision_id, decided_at)
);
SELECT create_hypertable('decision_records', 'decided_at');
CREATE INDEX idx_decisions_model_time ON decision_records (model_id, decided_at DESC);

CREATE TABLE metric_snapshots (
    snapshot_id  UUID        NOT NULL DEFAULT gen_random_uuid(),
    model_id     TEXT        NOT NULL REFERENCES model_registry(model_id),
    metric       metric_kind NOT NULL,
    target       TEXT        NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    window_end   TIMESTAMPTZ NOT NULL,
    window_size  INTEGER     NOT NULL,
    value        DOUBLE PRECISION NOT NULL,
    p_value      DOUBLE PRECISION,
    computed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (snapshot_id, window_end)
);
SELECT create_hypertable('metric_snapshots', 'window_end');
CREATE INDEX idx_metrics_lookup ON metric_snapshots (model_id, metric, target, window_end DESC);

CREATE TABLE policy_rules (
    rule_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_id    TEXT             NOT NULL REFERENCES model_registry(model_id),
    name        TEXT             NOT NULL,
    metric      metric_kind      NOT NULL,
    target      TEXT             NOT NULL,
    comparator  rule_comparator  NOT NULL,
    threshold   DOUBLE PRECISION NOT NULL,
    persistence INTEGER          NOT NULL DEFAULT 1 CHECK (persistence >= 1),
    severity    severity_level   NOT NULL,
    enabled     BOOLEAN          NOT NULL DEFAULT TRUE,
    created_by  TEXT             NOT NULL,
    rationale   TEXT,
    created_at  TIMESTAMPTZ      NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ      NOT NULL DEFAULT now(),
    deleted_at  TIMESTAMPTZ
);

-- alerts.snapshot_id is a logical reference: TimescaleDB cannot have a
-- foreign key that points at a hypertable.
CREATE TABLE alerts (
    alert_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id     UUID           NOT NULL REFERENCES policy_rules(rule_id),
    snapshot_id UUID           NOT NULL,
    model_id    TEXT           NOT NULL REFERENCES model_registry(model_id),
    window_end  TIMESTAMPTZ    NOT NULL,
    recovered_window_end TIMESTAMPTZ,  -- first non-breaching window after the breach (NULL while it lasts)
    severity    severity_level NOT NULL,
    status      alert_state    NOT NULL DEFAULT 'open',
    message     TEXT           NOT NULL,
    raised_at   TIMESTAMPTZ    NOT NULL DEFAULT now()
);
CREATE INDEX idx_alerts_feed ON alerts (model_id, status, raised_at DESC);
-- One alert per rule per window: re-running an evaluation cannot duplicate alerts.
CREATE UNIQUE INDEX uq_alerts_rule_window ON alerts (rule_id, window_end);

-- No foreign key: audit entries must outlive registry rows.
CREATE TABLE audit_log (
    entry_id   BIGSERIAL        PRIMARY KEY,
    logged_at  TIMESTAMPTZ      NOT NULL DEFAULT now(),
    model_id   TEXT,
    entry_type audit_entry_kind NOT NULL,
    ref_id     UUID,
    payload    JSONB            NOT NULL,
    prev_hash  CHAR(64)         NOT NULL,
    entry_hash CHAR(64)         NOT NULL UNIQUE
);
CREATE INDEX idx_audit_model_time ON audit_log (model_id, logged_at);
CREATE INDEX idx_audit_type_time  ON audit_log (entry_type, logged_at);
CREATE INDEX idx_audit_ref        ON audit_log (ref_id);

-- Append-only: block UPDATE, DELETE and TRUNCATE.
CREATE FUNCTION audit_log_block_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_no_update_delete
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_block_mutation();

CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block_mutation();

COMMIT;

-- Duplicate check on ingestion looks up (model_id, record_hash).
CREATE INDEX IF NOT EXISTS idx_decisions_model_hash ON decision_records (model_id, record_hash);
