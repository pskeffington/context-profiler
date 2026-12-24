import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"
MIGRATIONS = [
    (1, "experiments", ROOT / "migrations" / "0001_experiments.sql"),
    (2, "measurements", ROOT / "migrations" / "0002_measurements.sql"),
]
LEDGER = """CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL
) STRICT"""
UNMEASURED = [
    ("answer_quality", "requires model evaluation"),
    ("cache_hit", "requires inference server cache telemetry"),
    ("inference_latency", "requires live inference"),
    ("rendered_context_tokens", "totals sum isolated-segment counts and assumed framing; no rendered prompt is measured"),
]
RESULTS = []


class UnsupportedDatabase(Exception):
    pass


class MigrationChanged(Exception):
    pass


def check(name, condition, detail=""):
    RESULTS.append({"check": name, "passed": bool(condition), "detail": str(detail)})


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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
    try:
        connection.execute(LEDGER)
        recorded = connection.execute("SELECT coalesce(max(version), 0) FROM schema_migrations").fetchone()[0]
        if recorded > len(MIGRATIONS):
            raise UnsupportedDatabase(recorded)
        for version, name, path in MIGRATIONS:
            raw = path.read_bytes()
            row = connection.execute("SELECT sha256 FROM schema_migrations WHERE version = ?", (version,)).fetchone()
            if row is None:
                for statement in statements(raw.decode("utf-8")):
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations (version, name, sha256) VALUES (?, ?, ?)",
                    (version, name, hashlib.sha256(raw).hexdigest()),
                )
            elif row[0] != hashlib.sha256(raw).hexdigest():
                raise MigrationChanged(version)
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise


def fresh():
    connection = sqlite3.connect(":memory:", isolation_level=None)
    apply_migrations(connection)
    return connection


def record_run(connection, experiment, specification, report):
    spec_json = canonical(specification)
    spec_sha = digest(spec_json)
    row = connection.execute(
        "SELECT experiment_id, version FROM experiments WHERE name = ? AND specification_sha256 = ?",
        (experiment, spec_sha),
    ).fetchone()
    if row is None:
        version = connection.execute(
            "SELECT coalesce(max(version), 0) + 1 FROM experiments WHERE name = ?", (experiment,)
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO experiments (name, version, specification_sha256, specification_json) VALUES (?, ?, ?, ?)",
            (experiment, version, spec_sha, spec_json),
        )
        experiment_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
    else:
        experiment_id, version = row
    report_json = canonical(report)
    report_sha = digest(report_json)
    earlier = connection.execute(
        "SELECT report_sha256 FROM runs WHERE experiment_id = ? ORDER BY run_id DESC LIMIT 1", (experiment_id,)
    ).fetchone()
    accepted = int(all(report["acceptance"].values()))
    connection.execute(
        "INSERT INTO runs (experiment_id, evidence_class, report_sha256, report_json, accepted) VALUES (?, ?, ?, ?, ?)",
        (experiment_id, report["evidence_class"], report_sha, report_json, accepted),
    )
    run_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
    for task in report["tasks"]:
        for strategy in ("full_context", "profiled"):
            result = task[strategy]
            connection.execute(
                "INSERT INTO strategy_results (run_id, task_id, strategy, outcome, receipt_sha256, receipt_json) VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, task["task_id"], strategy, result["outcome"], result["receipt_sha256"], result["receipt_json"]),
            )
            measured = [
                ("input_tokens", result["input_tokens"], "approximate", "tokens"),
                ("charged_input_tokens", result["charged"], "approximate", "tokens"),
                ("input_capacity_tokens", result["capacity"], "exact", "tokens"),
            ]
            for metric, value, status, unit in measured:
                connection.execute(
                    "INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                    (run_id, task["task_id"], strategy, metric, status, value, unit),
                )
            for metric, reason in UNMEASURED:
                connection.execute(
                    "INSERT INTO metrics (run_id, task_id, strategy, metric, status, value, unit, reason) VALUES (?, ?, ?, ?, 'not_measured', NULL, NULL, ?)",
                    (run_id, task["task_id"], strategy, metric, reason),
                )
            for code, detail in result["failures"]:
                connection.execute(
                    "INSERT INTO failures (run_id, task_id, strategy, code, detail) VALUES (?, ?, ?, ?, ?)",
                    (run_id, task["task_id"], strategy, code, detail),
                )
    return {
        "experiment": experiment,
        "experiment_version": version,
        "run_id": run_id,
        "reproduced": None if earlier is None else earlier[0] == report_sha,
    }


def build(tamper=False):
    tasks, spec_tasks = [], []
    for task_file in sorted((FIXTURES / "tasks").glob("*.json")):
        task = json.loads(task_file.read_text(encoding="utf-8"))
        name = task["task_id"]
        spec_tasks.append({"task_id": name, "sha256": hashlib.sha256(task_file.read_bytes()).hexdigest()})
        expected = json.loads((FIXTURES / "expected" / f"{name}.json").read_text(encoding="utf-8"))
        entry = {"task_id": name}
        for strategy in ("full_context", "profiled"):
            projection = expected["strategies"][strategy]
            budget = projection["budget"]
            failures = []
            if projection["outcome"] == "over_budget":
                failures.append(["over_budget", f"{strategy} charges {budget['charged_input_tokens']} tokens"])
            if projection["outcome"] == "blocked":
                failures.append(["blocked", f"mandatory context exceeds capacity {budget['input_capacity_tokens']}"])
            text = canonical(projection)
            bump = 1 if tamper and name == "basic_profile" and strategy == "profiled" else 0
            entry[strategy] = {
                "outcome": projection["outcome"],
                "receipt_json": text,
                "receipt_sha256": digest(text),
                "input_tokens": budget["input_tokens"],
                "charged": budget["charged_input_tokens"] + bump,
                "capacity": budget["input_capacity_tokens"],
                "failures": failures,
            }
        tasks.append(entry)
    specification = {"tool_version": "0.1.0", "evidence_class": "simulated",
                     "counter": {"name": "utf8_bytes_heuristic"}, "tasks": spec_tasks}
    acceptance = {key: True for key in ("zero_lost_mandatory", "zero_role_changes", "zero_content_changes",
                                        "order_and_trust_preserved", "citation_integrity",
                                        "valid_token_budgets", "expected_outcomes")}
    report = {"evidence_class": "simulated", "acceptance": acceptance, "tasks": tasks}
    return specification, report


def dump(connection):
    queries = [
        "SELECT experiment_id, name, version, specification_sha256, specification_json FROM experiments ORDER BY experiment_id",
        "SELECT run_id, experiment_id, evidence_class, report_sha256, report_json, accepted FROM runs ORDER BY run_id",
        "SELECT run_id, task_id, strategy, outcome, receipt_sha256, receipt_json FROM strategy_results ORDER BY run_id, task_id, strategy",
        "SELECT run_id, task_id, strategy, metric, status, value, unit, reason FROM metrics ORDER BY run_id, task_id, strategy, metric",
        "SELECT run_id, task_id, strategy, code, detail FROM failures ORDER BY run_id, task_id, strategy, code, detail",
    ]
    return [connection.execute(query).fetchall() for query in queries]


def count(connection, table):
    return connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def main():
    connection = fresh()
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    rows = connection.execute("SELECT version, name, sha256 FROM schema_migrations ORDER BY version").fetchall()
    check("ledger_matches_raw_file_bytes", [(v, n, s) for v, n, s in rows] == [
        (v, n, hashlib.sha256(p.read_bytes()).hexdigest()) for v, n, p in MIGRATIONS], rows)
    apply_migrations(connection)
    check("reapplication_is_idempotent", count(connection, "schema_migrations") == 2)

    tampered = fresh()
    tampered.execute("UPDATE schema_migrations SET sha256 = ? WHERE version = 1", ("0" * 64,))
    try:
        apply_migrations(tampered)
        raised = None
    except MigrationChanged as error:
        raised = str(error)
    check("tampered_migration_is_refused", raised == "1", raised)
    check("refused_migration_leaves_ledger_unchanged",
          tampered.execute("SELECT sha256 FROM schema_migrations WHERE version = 1").fetchone()[0] == "0" * 64)

    forward = fresh()
    forward.execute("INSERT INTO schema_migrations (version, name, sha256) VALUES (3, 'future', ?)", ("f" * 64,))
    try:
        apply_migrations(forward)
        future = None
    except UnsupportedDatabase as error:
        future = str(error)
    check("newer_schema_is_refused", future == "3", future)

    specification, report = build()
    first = record_run(connection, "m01-persistence", specification, report)
    second = record_run(connection, "m01-persistence", specification, report)
    changed = build(tamper=True)[1]
    third = record_run(connection, "m01-persistence", specification, changed)
    check("reproduction_flags", [first["reproduced"], second["reproduced"], third["reproduced"]] == [None, True, False],
          [first["reproduced"], second["reproduced"], third["reproduced"]])
    check("experiment_version_unchanged_for_same_specification", second["experiment_version"] == 1)
    expected_strategy = 3 * len(report["tasks"]) * 2
    check("strategy_result_rows", count(connection, "strategy_results") == expected_strategy, count(connection, "strategy_results"))
    check("metric_rows", count(connection, "metrics") == expected_strategy * (3 + len(UNMEASURED)), count(connection, "metrics"))
    failures_per_run = sum(len(task[s]["failures"]) for task in report["tasks"] for s in ("full_context", "profiled"))
    check("failure_rows", count(connection, "failures") == 3 * failures_per_run, count(connection, "failures"))
    check("foreign_keys_clean", connection.execute("PRAGMA foreign_key_check").fetchall() == [])

    connection.execute("DELETE FROM runs WHERE run_id = 1")
    per_run_metrics = len(report["tasks"]) * 2 * (3 + len(UNMEASURED))
    check("run_delete_cascades", count(connection, "strategy_results") == 2 * expected_strategy // 3
          and count(connection, "metrics") == 2 * per_run_metrics
          and count(connection, "failures") == 2 * failures_per_run,
          [count(connection, t) for t in ("strategy_results", "metrics", "failures")])

    left = fresh()
    right = fresh()
    for target in (left, right):
        record_run(target, "m01-determinism", specification, report)
        record_run(target, "m01-determinism", specification, report)
    check("persistence_is_deterministic", dump(left) == dump(right))

    fresh_name = record_run(fresh(), "m01-new-spec", {"tool_version": "0.1.0", "tasks": []}, report)
    other = fresh()
    record_run(other, "m01-versioned", specification, report)
    versioned = record_run(other, "m01-versioned", {"tool_version": "0.2.0", "tasks": []}, report)
    check("new_specification_increments_version", versioned["experiment_version"] == 2, versioned["experiment_version"])
    try:
        other.execute("INSERT INTO experiments (name, version, specification_sha256, specification_json) VALUES ('m01-versioned', 2, ?, '{}')", ("a" * 64,))
        duplicate = "accepted"
    except sqlite3.IntegrityError as error:
        duplicate = str(error)
    check("duplicate_name_version_rejected", duplicate.startswith("UNIQUE"), duplicate)
    check("expected_tables_present", {"experiments", "runs", "strategy_results", "metrics", "failures", "schema_migrations"} <= tables)

    passed = sum(1 for result in RESULTS if result["passed"])
    summary = {"sqlite_version": sqlite3.sqlite_version, "checks": len(RESULTS), "passed": passed,
               "failed": len(RESULTS) - passed, "mirror_of": "src/storage.rs",
               "rust_executed": False}
    print(json.dumps({"summary": summary, "results": RESULTS}, indent=2))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
