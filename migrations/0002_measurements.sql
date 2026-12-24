CREATE TABLE strategy_results (
    run_id INTEGER NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    task_id TEXT NOT NULL,
    strategy TEXT NOT NULL CHECK (strategy IN ('full_context', 'profiled')),
    outcome TEXT NOT NULL CHECK (outcome IN ('assembled', 'over_budget', 'blocked')),
    receipt_sha256 TEXT NOT NULL CHECK (length(receipt_sha256) = 64),
    receipt_json TEXT NOT NULL CHECK (json_valid(receipt_json)),
    PRIMARY KEY (run_id, task_id, strategy)
) STRICT, WITHOUT ROWID;

CREATE TABLE metrics (
    run_id INTEGER NOT NULL,
    task_id TEXT NOT NULL,
    strategy TEXT NOT NULL,
    metric TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('exact', 'approximate', 'not_measured')),
    value INTEGER,
    unit TEXT,
    reason TEXT,
    PRIMARY KEY (run_id, task_id, strategy, metric),
    FOREIGN KEY (run_id, task_id, strategy)
        REFERENCES strategy_results (run_id, task_id, strategy) ON DELETE CASCADE,
    CHECK ((status = 'not_measured') = (value IS NULL)),
    CHECK ((status = 'not_measured') = (unit IS NULL)),
    CHECK ((status = 'not_measured') = (reason IS NOT NULL))
) STRICT, WITHOUT ROWID;

CREATE TABLE failures (
    failure_id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL,
    task_id TEXT NOT NULL,
    strategy TEXT NOT NULL,
    code TEXT NOT NULL CHECK (
        code IN ('over_budget', 'blocked', 'unexpected_outcome', 'fact_lost', 'audit_violation')
    ),
    detail TEXT NOT NULL,
    FOREIGN KEY (run_id, task_id, strategy)
        REFERENCES strategy_results (run_id, task_id, strategy) ON DELETE CASCADE
) STRICT;

CREATE INDEX failures_by_run ON failures (run_id, code);
