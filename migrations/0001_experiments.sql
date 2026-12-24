CREATE TABLE experiments (
    experiment_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(name) > 0),
    version INTEGER NOT NULL CHECK (version >= 1),
    specification_sha256 TEXT NOT NULL CHECK (length(specification_sha256) = 64),
    specification_json TEXT NOT NULL CHECK (json_valid(specification_json)),
    UNIQUE (name, version),
    UNIQUE (name, specification_sha256)
) STRICT;

CREATE TABLE runs (
    run_id INTEGER PRIMARY KEY,
    experiment_id INTEGER NOT NULL REFERENCES experiments (experiment_id),
    evidence_class TEXT NOT NULL CHECK (evidence_class IN ('simulated', 'live_inference')),
    report_sha256 TEXT NOT NULL CHECK (length(report_sha256) = 64),
    report_json TEXT NOT NULL CHECK (json_valid(report_json)),
    accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)),
    recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE INDEX runs_by_experiment ON runs (experiment_id, run_id);
