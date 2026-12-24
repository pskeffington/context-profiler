use std::path::Path;

use rusqlite::{params, Connection, OptionalExtension, Transaction};
use serde::Serialize;

use crate::contract::{
    Exactness, Failure, Receipt, Strategy, StrategyMetrics, TokenCount, UnmeasuredMetric,
};
use crate::encoding::{compact_json, sha256_hex};
use crate::error::ProfilerError;
use crate::evaluation::{Comparison, ExperimentSpecification};

struct Migration {
    version: i64,
    name: &'static str,
    sql: &'static str,
}

const MIGRATIONS: [Migration; 2] = [
    Migration {
        version: 1,
        name: "experiments",
        sql: include_str!("../migrations/0001_experiments.sql"),
    },
    Migration {
        version: 2,
        name: "measurements",
        sql: include_str!("../migrations/0002_measurements.sql"),
    },
];

const MIGRATION_LEDGER: &str = "CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL
) STRICT";

const INSERT_METRIC: &str = "INSERT INTO metrics
    (run_id, task_id, strategy, metric, status, value, unit, reason)
    VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)";

pub struct ExperimentStore {
    connection: Connection,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct RunRecord {
    pub experiment: String,
    pub experiment_version: i64,
    pub run_id: i64,
    pub reproduced: Option<bool>,
}

struct MetricRow {
    metric: String,
    status: &'static str,
    value: Option<i64>,
    unit: Option<&'static str>,
    reason: Option<String>,
}

struct StrategyScope<'a> {
    run_id: i64,
    task_id: &'a str,
    strategy: String,
}

impl ExperimentStore {
    pub fn open(path: &Path) -> Result<Self, ProfilerError> {
        Self::initialize(Connection::open(path)?)
    }

    pub fn open_in_memory() -> Result<Self, ProfilerError> {
        Self::initialize(Connection::open_in_memory()?)
    }

    pub fn connection(&self) -> &Connection {
        &self.connection
    }

    pub fn schema_version(&self) -> Result<i64, ProfilerError> {
        read_schema_version(&self.connection)
    }

    pub fn record(
        &mut self,
        experiment: &str,
        comparison: &Comparison,
    ) -> Result<RunRecord, ProfilerError> {
        let transaction = self.connection.transaction()?;
        let (experiment_id, experiment_version) =
            resolve_experiment(&transaction, experiment, &comparison.specification)?;
        let report = &comparison.report;
        let report_json = compact_json("comparison report", report)?;
        let report_sha256 = sha256_hex(report_json.as_bytes());
        let earlier: Option<String> = transaction
            .query_row(
                "SELECT report_sha256 FROM runs WHERE experiment_id = ?1 ORDER BY run_id DESC LIMIT 1",
                params![experiment_id],
                |row| row.get(0),
            )
            .optional()?;
        transaction.execute(
            "INSERT INTO runs (experiment_id, evidence_class, report_sha256, report_json, accepted)
             VALUES (?1, ?2, ?3, ?4, ?5)",
            params![
                experiment_id,
                label(&report.evidence_class)?,
                report_sha256,
                report_json,
                report.acceptance.passed()
            ],
        )?;
        let run_id = transaction.last_insert_rowid();
        for entry in &comparison.receipts {
            insert_strategy_result(&transaction, run_id, &entry.task_id, &entry.receipt)?;
        }
        for task in &report.tasks {
            for (strategy, metrics) in [
                (Strategy::FullContext, &task.full_context),
                (Strategy::Profiled, &task.profiled),
            ] {
                let scope = StrategyScope {
                    run_id,
                    task_id: &task.task_id,
                    strategy: label(&strategy)?,
                };
                insert_metrics(&transaction, &scope, metrics, &report.unmeasured)?;
                insert_failures(&transaction, &scope, strategy, &task.failures)?;
            }
        }
        transaction.commit()?;
        Ok(RunRecord {
            experiment: experiment.to_owned(),
            experiment_version,
            run_id,
            reproduced: earlier.map(|sha256| sha256 == report_sha256),
        })
    }

    fn initialize(mut connection: Connection) -> Result<Self, ProfilerError> {
        connection.execute_batch("PRAGMA foreign_keys = ON")?;
        apply_migrations(&mut connection)?;
        Ok(Self { connection })
    }
}

fn apply_migrations(connection: &mut Connection) -> Result<(), ProfilerError> {
    let transaction = connection.transaction()?;
    transaction.execute_batch(MIGRATION_LEDGER)?;
    let recorded_version = read_schema_version(&transaction)?;
    if recorded_version > MIGRATIONS.len() as i64 {
        return Err(ProfilerError::UnsupportedDatabase(recorded_version));
    }
    for migration in &MIGRATIONS {
        let sha256 = sha256_hex(migration.sql.as_bytes());
        let recorded: Option<String> = transaction
            .query_row(
                "SELECT sha256 FROM schema_migrations WHERE version = ?1",
                params![migration.version],
                |row| row.get(0),
            )
            .optional()?;
        match recorded {
            Some(recorded) if recorded == sha256 => {}
            Some(_) => return Err(ProfilerError::MigrationChanged(migration.version)),
            None => {
                transaction.execute_batch(migration.sql)?;
                transaction.execute(
                    "INSERT INTO schema_migrations (version, name, sha256) VALUES (?1, ?2, ?3)",
                    params![migration.version, migration.name, sha256],
                )?;
            }
        }
    }
    transaction.commit()?;
    Ok(())
}

fn read_schema_version(connection: &Connection) -> Result<i64, ProfilerError> {
    let version = connection.query_row(
        "SELECT coalesce(max(version), 0) FROM schema_migrations",
        params![],
        |row| row.get(0),
    )?;
    Ok(version)
}

fn resolve_experiment(
    transaction: &Transaction,
    name: &str,
    specification: &ExperimentSpecification,
) -> Result<(i64, i64), ProfilerError> {
    let specification_json = compact_json("experiment specification", specification)?;
    let sha256 = sha256_hex(specification_json.as_bytes());
    let existing: Option<(i64, i64)> = transaction
        .query_row(
            "SELECT experiment_id, version FROM experiments
             WHERE name = ?1 AND specification_sha256 = ?2",
            params![name, sha256],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )
        .optional()?;
    if let Some(experiment) = existing {
        return Ok(experiment);
    }
    let version: i64 = transaction.query_row(
        "SELECT coalesce(max(version), 0) + 1 FROM experiments WHERE name = ?1",
        params![name],
        |row| row.get(0),
    )?;
    transaction.execute(
        "INSERT INTO experiments (name, version, specification_sha256, specification_json)
         VALUES (?1, ?2, ?3, ?4)",
        params![name, version, sha256, specification_json],
    )?;
    Ok((transaction.last_insert_rowid(), version))
}

fn insert_strategy_result(
    transaction: &Transaction,
    run_id: i64,
    task_id: &str,
    receipt: &Receipt,
) -> Result<(), ProfilerError> {
    let receipt_json = compact_json("receipt", receipt)?;
    transaction.execute(
        "INSERT INTO strategy_results
         (run_id, task_id, strategy, outcome, receipt_sha256, receipt_json)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
        params![
            run_id,
            task_id,
            label(&receipt.strategy)?,
            label(&receipt.outcome)?,
            sha256_hex(receipt_json.as_bytes()),
            receipt_json
        ],
    )?;
    Ok(())
}

fn insert_metrics(
    transaction: &Transaction,
    scope: &StrategyScope,
    metrics: &StrategyMetrics,
    unmeasured: &[UnmeasuredMetric],
) -> Result<(), ProfilerError> {
    for row in metric_rows(metrics, unmeasured)? {
        transaction.execute(
            INSERT_METRIC,
            params![
                scope.run_id,
                scope.task_id,
                scope.strategy,
                row.metric,
                row.status,
                row.value,
                row.unit,
                row.reason
            ],
        )?;
    }
    Ok(())
}

fn insert_failures(
    transaction: &Transaction,
    scope: &StrategyScope,
    strategy: Strategy,
    failures: &[Failure],
) -> Result<(), ProfilerError> {
    for failure in failures
        .iter()
        .filter(|failure| failure.strategy == strategy)
    {
        transaction.execute(
            "INSERT INTO failures (run_id, task_id, strategy, code, detail)
             VALUES (?1, ?2, ?3, ?4, ?5)",
            params![
                scope.run_id,
                scope.task_id,
                scope.strategy,
                label(&failure.code)?,
                failure.detail
            ],
        )?;
    }
    Ok(())
}

fn metric_rows(
    metrics: &StrategyMetrics,
    unmeasured: &[UnmeasuredMetric],
) -> Result<Vec<MetricRow>, ProfilerError> {
    let estimate = metrics.input_tokens.exactness;
    let mut measured: Vec<(&str, u64, Exactness, &'static str)> = vec![
        (
            "input_tokens",
            metrics.input_tokens.count,
            estimate,
            "tokens",
        ),
        (
            "charged_input_tokens",
            metrics.charged_input_tokens,
            estimate,
            "tokens",
        ),
        (
            "input_capacity_tokens",
            metrics.input_capacity_tokens,
            Exactness::Exact,
            "tokens",
        ),
    ];
    if let Some(audit) = &metrics.audit {
        let citations = &audit.citations;
        for (metric, value) in [
            ("mandatory_required", audit.mandatory.required),
            ("mandatory_retained", audit.mandatory.retained),
            ("role_changes", audit.role_changes.len() as u64),
            ("citation_references", citations.references),
            ("citations_unresolved", citations.unresolved.len() as u64),
            ("sources_available", citations.sources_available),
            ("sources_retained", citations.sources_retained),
        ] {
            measured.push((metric, value, Exactness::Exact, "items"));
        }
    }
    if let Some(facts) = &metrics.facts {
        measured.push(("facts_required", facts.required, Exactness::Exact, "items"));
        measured.push(("facts_retained", facts.retained, Exactness::Exact, "items"));
    }
    if let Some(reuse) = &metrics.prefix_reuse {
        measured.push((
            "reusable_prefix_tokens",
            reuse.reusable_tokens,
            estimate,
            "tokens",
        ));
        measured.push((
            "remaining_prefix_tokens",
            reuse.remaining_tokens,
            estimate,
            "tokens",
        ));
    }
    let mut rows: Vec<MetricRow> = Vec::new();
    for (metric, count, exactness, unit) in measured {
        rows.push(measured_row(metric, TokenCount { count, exactness }, unit)?);
    }
    rows.extend(unmeasured.iter().map(|metric| MetricRow {
        metric: metric.metric.clone(),
        status: "not_measured",
        value: None,
        unit: None,
        reason: Some(metric.reason.clone()),
    }));
    Ok(rows)
}

fn measured_row(
    metric: &str,
    measurement: TokenCount,
    unit: &'static str,
) -> Result<MetricRow, ProfilerError> {
    let value = i64::try_from(measurement.count)
        .map_err(|_| ProfilerError::IntegerRange(measurement.count))?;
    Ok(MetricRow {
        metric: metric.to_owned(),
        status: match measurement.exactness {
            Exactness::Exact => "exact",
            Exactness::Approximate => "approximate",
        },
        value: Some(value),
        unit: Some(unit),
        reason: None,
    })
}

fn label<T: Serialize>(value: &T) -> Result<String, ProfilerError> {
    let encoded = compact_json("label", value)?;
    Ok(encoded.trim_matches('"').to_owned())
}
