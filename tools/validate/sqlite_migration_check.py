import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = [
    (1, "experiments", ROOT / "migrations" / "0001_experiments.sql"),
    (2, "measurements", ROOT / "migrations" / "0002_measurements.sql"),
]
LEDGER = """CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL
) STRICT"""
HEX64 = "a" * 64
RESULTS = []


def statements(script):
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip():
                yield buffer
            buffer = ""
    if buffer.strip():
        raise ValueError("incomplete trailing SQL")


def apply_migrations(connection):
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("BEGIN")
    connection.execute(LEDGER)
    for version, name, path in MIGRATIONS:
        raw = path.read_bytes()
        sql = raw.decode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        recorded = connection.execute("SELECT sha256 FROM schema_migrations WHERE version = ?", (version,)).fetchone()
        if recorded is None:
            for statement in statements(sql):
                connection.execute(statement)
            connection.execute("INSERT INTO schema_migrations (version, name, sha256) VALUES (?, ?, ?)", (version, name, digest))
        elif recorded[0] != digest:
            raise RuntimeError(f"migration {version} checksum changed")
    connection.execute("COMMIT")


def check(name, condition, detail=""):
    RESULTS.append({"check": name, "passed": bool(condition), "detail": detail})


def expect_failure(connection, name, sql, parameters=()):
    try:
        connection.execute(sql, parameters)
    except sqlite3.Error as error:
        check(name, True, type(error).__name__ + ": " + str(error))
    else:
        check(name, False, "statement was accepted")


def main():
    connection = sqlite3.connect(":memory:", isolation_level=None)
    apply_migrations(connection)
    version = connection.execute("SELECT coalesce(max(version), 0) FROM schema_migrations").fetchone()[0]
    check("schema_version_is_2", version == 2, f"version={version}")
    apply_migrations(connection)
    rows = connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]
    check("reapplication_is_idempotent", rows == 2, f"ledger rows={rows}")
    tables = sorted(row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'"))
    check("expected_tables_present", tables == ["experiments", "failures", "metrics", "runs", "schema_migrations", "strategy_results"], str(tables))
    check("foreign_keys_enforced", connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1)

    connection.execute("INSERT INTO experiments (name, version, specification_sha256, specification_json) VALUES ('m01', 1, ?, '{\"tool_version\":\"0.1.0\"}')", (HEX64,))
    connection.execute("INSERT INTO runs (experiment_id, evidence_class, report_sha256, report_json, accepted) VALUES (1, 'simulated', ?, '{}', 1)", (HEX64,))
    connection.execute("INSERT INTO strategy_results (run_id, task_id, strategy, outcome, receipt_sha256, receipt_json) VALUES (1, 'basic_profile', 'profiled', 'assembled', ?, '{}')", (HEX64,))
    connection.execute("INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'basic_profile', 'profiled', 'input_tokens', 'approximate', 147, 'tokens', NULL)")
    connection.execute("INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'basic_profile', 'profiled', 'cache_hit', 'not_measured', NULL, NULL, 'requires inference server cache telemetry')")
    connection.execute("INSERT INTO failures (run_id, task_id, strategy, code, detail) VALUES (1, 'basic_profile', 'profiled', 'fact_lost', 'example')")
    check("valid_rows_accepted", True)
    stored = connection.execute("SELECT value FROM metrics WHERE metric='input_tokens'").fetchone()[0]
    check("integer_value_round_trips", stored == 147, str(stored))

    expect_failure(connection, "reject_empty_experiment_name", "INSERT INTO experiments (name, version, specification_sha256, specification_json) VALUES ('', 1, ?, '{}')", (HEX64,))
    expect_failure(connection, "reject_duplicate_experiment_version", "INSERT INTO experiments (name, version, specification_sha256, specification_json) VALUES ('m01', 1, ?, '{\"x\":1}')", ("b" * 64,))
    expect_failure(connection, "reject_invalid_specification_json", "INSERT INTO experiments (name, version, specification_sha256, specification_json) VALUES ('m02', 1, ?, 'not json')", (HEX64,))
    expect_failure(connection, "reject_unknown_evidence_class", "INSERT INTO runs (experiment_id, evidence_class, report_sha256, report_json, accepted) VALUES (1, 'bogus', ?, '{}', 0)", (HEX64,))
    expect_failure(connection, "reject_short_report_hash", "INSERT INTO runs (experiment_id, evidence_class, report_sha256, report_json, accepted) VALUES (1, 'simulated', 'abc', '{}', 0)")
    expect_failure(connection, "reject_unknown_outcome", "INSERT INTO strategy_results (run_id, task_id, strategy, outcome, receipt_sha256, receipt_json) VALUES (1, 't2', 'profiled', 'overbudget', ?, '{}')", (HEX64,))
    expect_failure(connection, "reject_text_in_integer_run_id", "INSERT INTO strategy_results (run_id, task_id, strategy, outcome, receipt_sha256, receipt_json) VALUES ('one', 't3', 'profiled', 'assembled', ?, '{}')", (HEX64,))
    expect_failure(connection, "reject_not_measured_with_value", "INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'basic_profile', 'profiled', 'x1', 'not_measured', 5, NULL, 'r')")
    expect_failure(connection, "reject_measured_without_value", "INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'basic_profile', 'profiled', 'x2', 'exact', NULL, 'tokens', NULL)")
    expect_failure(connection, "reject_measured_with_reason", "INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'basic_profile', 'profiled', 'x3', 'exact', 1, 'tokens', 'stray')")
    expect_failure(connection, "reject_metric_without_strategy_result", "INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'missing_task', 'profiled', 'x4', 'exact', 1, 'tokens', NULL)")
    expect_failure(connection, "reject_unknown_failure_code", "INSERT INTO failures (run_id, task_id, strategy, code, detail) VALUES (1, 'basic_profile', 'profiled', 'mystery', 'x')")
    expect_failure(connection, "reject_failure_without_strategy_result", "INSERT INTO failures (run_id, task_id, strategy, code, detail) VALUES (1, 'nope', 'profiled', 'fact_lost', 'x')")
    expect_failure(connection, "reject_text_in_strict_integer_column", "INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'basic_profile', 'profiled', 'x5', 'exact', 'many', 'tokens', NULL)")

    connection.execute("INSERT INTO strategy_results (run_id, task_id, strategy, outcome, receipt_sha256, receipt_json) VALUES (1, 'extra', 'full_context', 'over_budget', ?, '{}')", (HEX64,))
    connection.execute("INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (1, 'extra', 'full_context', 'input_tokens', 'approximate', 300, 'tokens', NULL)")
    connection.execute("INSERT INTO failures (run_id, task_id, strategy, code, detail) VALUES (1, 'extra', 'full_context', 'over_budget', 'example')")
    connection.execute("DELETE FROM runs WHERE run_id = 1")
    remaining = {table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("runs", "strategy_results", "metrics", "failures")}
    check("run_deletion_cascades", remaining == {"runs": 0, "strategy_results": 0, "metrics": 0, "failures": 0}, json.dumps(remaining))

    passed = sum(1 for result in RESULTS if result["passed"])
    summary = {"sqlite_version": sqlite3.sqlite_version, "checks": len(RESULTS), "passed": passed, "failed": len(RESULTS) - passed}
    print(json.dumps({"summary": summary, "results": RESULTS}, indent=2))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
