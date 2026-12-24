use std::fs;
use std::path::{Path, PathBuf};

use serde::Serialize;

use crate::audit::{audit_context, list_violations};
use crate::contract::{
    Acceptance, AggregateReduction, AssembledContext, ComparisonReport, ComparisonSummary,
    ComparisonTask, ContextAudit, CounterIdentity, EvidenceClass, Fact, Failure, FailureCode,
    Outcome, Receipt, Retention, RetentionTotals, Strategy, StrategyMetrics, TaskComparison,
    TokenReduction, COMPARISON_SCHEMA, PPM, TASK_SCHEMA,
};
use crate::encoding::{json_sha256, parse_json, read_text, sha256_hex};
use crate::error::ProfilerError;
use crate::ingestion::{base_directory, normalize_request, NormalizedRequest};
use crate::measurement::TokenCounter;
use crate::pipeline::{run_strategy, unmeasured_metrics, TOOL_VERSION};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LoadedTask {
    pub task_id: String,
    pub sha256: String,
    pub expected_outcome: Outcome,
    pub facts: Vec<Fact>,
    pub request: NormalizedRequest,
    pub previous_request: Option<NormalizedRequest>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ExperimentSpecification {
    pub tool_version: String,
    pub evidence_class: EvidenceClass,
    pub counter: CounterIdentity,
    pub tasks: Vec<TaskFingerprint>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct TaskFingerprint {
    pub task_id: String,
    pub sha256: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TaskReceipt {
    pub task_id: String,
    pub receipt: Receipt,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Comparison {
    pub specification: ExperimentSpecification,
    pub report: ComparisonReport,
    pub receipts: Vec<TaskReceipt>,
}

pub fn load_tasks(directory: &Path) -> Result<Vec<LoadedTask>, ProfilerError> {
    let mut paths = list_task_files(directory).map_err(|source| ProfilerError::FileAccess {
        path: directory.display().to_string(),
        source,
    })?;
    paths.sort();
    let mut tasks: Vec<LoadedTask> = Vec::new();
    for path in &paths {
        let task = load_task(path)?;
        if tasks.iter().any(|other| other.task_id == task.task_id) {
            return Err(invalid_task(&task.task_id, "task_id is duplicated"));
        }
        tasks.push(task);
    }
    if tasks.is_empty() {
        return Err(invalid_task("*", "the directory contains no task files"));
    }
    Ok(tasks)
}

pub fn load_task(path: &Path) -> Result<LoadedTask, ProfilerError> {
    let text = read_text(path)?;
    let task: ComparisonTask = parse_json(path, &text)?;
    let task_id = task.task_id;
    if task.schema != TASK_SCHEMA {
        return Err(invalid_task(&task_id, "schema is unsupported"));
    }
    let directory = base_directory(path);
    let request = normalize_request(task.request, directory)
        .map_err(|error| invalid_task(&task_id, &error.to_string()))?;
    let previous_request = task
        .previous_request
        .map(|previous| normalize_request(previous, directory))
        .transpose()
        .map_err(|error| invalid_task(&task_id, &error.to_string()))?;
    for fact in &task.facts {
        let is_present = request
            .items
            .iter()
            .any(|item| item.text.contains(fact.text.as_str()));
        if !is_present {
            let detail = format!("fact `{}` is absent from the request", fact.fact_id);
            return Err(invalid_task(&task_id, &detail));
        }
    }
    Ok(LoadedTask {
        task_id,
        sha256: sha256_hex(text.as_bytes()),
        expected_outcome: task.expected_outcome,
        facts: task.facts,
        request,
        previous_request,
    })
}

pub fn compare_tasks(
    tasks: &[LoadedTask],
    counter: &dyn TokenCounter,
) -> Result<Comparison, ProfilerError> {
    let mut comparisons: Vec<TaskComparison> = Vec::new();
    let mut receipts: Vec<TaskReceipt> = Vec::new();
    for task in tasks {
        let (full_context, full_receipt) = evaluate(Strategy::FullContext, task, counter)?;
        let (profiled, profiled_receipt) = evaluate(Strategy::Profiled, task, counter)?;
        for receipt in [full_receipt, profiled_receipt] {
            receipts.push(TaskReceipt {
                task_id: task.task_id.clone(),
                receipt,
            });
        }
        let token_reduction = profiled.audit.as_ref().and_then(|_| {
            measure_reduction(full_context.input_tokens.count, profiled.input_tokens.count)
        });
        let mut failures = collect_failures(Strategy::FullContext, task, &full_context);
        failures.extend(collect_failures(Strategy::Profiled, task, &profiled));
        comparisons.push(TaskComparison {
            task_id: task.task_id.clone(),
            expected_outcome: task.expected_outcome,
            full_context,
            profiled,
            token_reduction,
            failures,
        });
    }
    let specification = ExperimentSpecification {
        tool_version: TOOL_VERSION.to_owned(),
        evidence_class: EvidenceClass::Simulated,
        counter: counter.identity().clone(),
        tasks: tasks
            .iter()
            .map(|task| TaskFingerprint {
                task_id: task.task_id.clone(),
                sha256: task.sha256.clone(),
            })
            .collect(),
    };
    let report = ComparisonReport {
        schema: COMPARISON_SCHEMA.to_owned(),
        tool_version: TOOL_VERSION.to_owned(),
        evidence_class: EvidenceClass::Simulated,
        counter: counter.identity().clone(),
        summary: summarize(&comparisons),
        acceptance: assess(&comparisons),
        tasks: comparisons,
        unmeasured: unmeasured_metrics(),
    };
    Ok(Comparison {
        specification,
        report,
        receipts,
    })
}

fn list_task_files(directory: &Path) -> Result<Vec<PathBuf>, std::io::Error> {
    let mut paths = Vec::new();
    for entry in fs::read_dir(directory)? {
        let path = entry?.path();
        if path
            .extension()
            .is_some_and(|extension| extension == "json")
        {
            paths.push(path);
        }
    }
    Ok(paths)
}

fn invalid_task(task_id: &str, detail: &str) -> ProfilerError {
    ProfilerError::InvalidTask {
        task_id: task_id.to_owned(),
        detail: detail.to_owned(),
    }
}

fn evaluate(
    strategy: Strategy,
    task: &LoadedTask,
    counter: &dyn TokenCounter,
) -> Result<(StrategyMetrics, Receipt), ProfilerError> {
    let previous = match &task.previous_request {
        Some(request) => Some(run_strategy(strategy, request, counter, None)?.receipt),
        None => None,
    };
    let profile = run_strategy(strategy, &task.request, counter, previous.as_ref())?;
    let receipt = profile.receipt;
    let audit = match &profile.context {
        Some(context) => Some(audit_context(&task.request, context, &receipt, counter)?),
        None => None,
    };
    let facts = profile
        .context
        .as_ref()
        .map(|context| measure_facts(&task.facts, context));
    let metrics = StrategyMetrics {
        outcome: receipt.outcome,
        receipt_sha256: json_sha256("receipt", &receipt)?,
        input_tokens: receipt.budget.input_tokens,
        charged_input_tokens: receipt.budget.charged_input_tokens,
        input_capacity_tokens: receipt.budget.input_capacity_tokens,
        audit,
        facts,
        prefix_reuse: receipt
            .prefix
            .as_ref()
            .and_then(|prefix| prefix.reuse.clone()),
    };
    Ok((metrics, receipt))
}

fn measure_facts(facts: &[Fact], context: &AssembledContext) -> Retention {
    let lost: Vec<String> = facts
        .iter()
        .filter(|fact| {
            !context
                .messages
                .iter()
                .any(|message| message.content.contains(fact.text.as_str()))
        })
        .map(|fact| fact.fact_id.clone())
        .collect();
    Retention {
        required: facts.len() as u64,
        retained: (facts.len() - lost.len()) as u64,
        lost,
    }
}

fn measure_reduction(full_context_tokens: u64, profiled_tokens: u64) -> Option<TokenReduction> {
    if full_context_tokens == 0 {
        return None;
    }
    let baseline = full_context_tokens as i64;
    let tokens = baseline - profiled_tokens as i64;
    Some(TokenReduction {
        tokens,
        ppm: tokens * PPM as i64 / baseline,
    })
}

fn collect_failures(
    strategy: Strategy,
    task: &LoadedTask,
    metrics: &StrategyMetrics,
) -> Vec<Failure> {
    let charged = metrics.charged_input_tokens;
    let capacity = metrics.input_capacity_tokens;
    let mut findings: Vec<(FailureCode, String)> = Vec::new();
    match metrics.outcome {
        Outcome::Assembled => {}
        Outcome::OverBudget => findings.push((
            FailureCode::OverBudget,
            format!("full context charges {charged} tokens against a capacity of {capacity}"),
        )),
        Outcome::Blocked => findings.push((
            FailureCode::Blocked,
            format!("mandatory context charges {charged} tokens against a capacity of {capacity}"),
        )),
    }
    if strategy == Strategy::Profiled && metrics.outcome != task.expected_outcome {
        let detail = "outcome differs from the expected outcome".to_owned();
        findings.push((FailureCode::UnexpectedOutcome, detail));
    }
    if let Some(facts) = &metrics.facts {
        for fact_id in &facts.lost {
            findings.push((FailureCode::FactLost, fact_id.clone()));
        }
    }
    if let Some(audit) = &metrics.audit {
        for violation in list_violations(audit, metrics.outcome) {
            findings.push((FailureCode::AuditViolation, violation));
        }
    }
    findings
        .into_iter()
        .map(|(code, detail)| Failure {
            strategy,
            code,
            detail,
        })
        .collect()
}

fn summarize(comparisons: &[TaskComparison]) -> ComparisonSummary {
    let compared: Vec<&TaskComparison> = comparisons
        .iter()
        .filter(|comparison| comparison.token_reduction.is_some())
        .collect();
    let feasible: Vec<&TaskComparison> = compared
        .iter()
        .copied()
        .filter(|comparison| comparison.full_context.outcome == Outcome::Assembled)
        .collect();
    let audits = profiled_audits(comparisons);
    let references: u64 = audits.iter().map(|audit| audit.citations.references).sum();
    let unresolved: u64 = audits
        .iter()
        .map(|audit| audit.citations.unresolved.len() as u64)
        .sum();
    let facts: Vec<&Retention> = comparisons
        .iter()
        .filter_map(|comparison| comparison.profiled.facts.as_ref())
        .collect();
    let mandatory: Vec<&Retention> = audits.iter().map(|audit| &audit.mandatory).collect();
    ComparisonSummary {
        tasks: comparisons.len() as u64,
        profiled_assembled: compared.len() as u64,
        profiled_blocked: comparisons
            .iter()
            .filter(|comparison| comparison.profiled.outcome == Outcome::Blocked)
            .count() as u64,
        full_context_over_budget: comparisons
            .iter()
            .filter(|comparison| comparison.full_context.outcome == Outcome::OverBudget)
            .count() as u64,
        reduction_all: aggregate_reduction(&compared),
        reduction_feasible_baseline: aggregate_reduction(&feasible),
        mandatory: total_retention(&mandatory),
        citations: RetentionTotals {
            required: references,
            retained: references - unresolved,
        },
        facts: total_retention(&facts),
    }
}

fn aggregate_reduction(comparisons: &[&TaskComparison]) -> AggregateReduction {
    let full_context_tokens: u64 = comparisons
        .iter()
        .map(|comparison| comparison.full_context.input_tokens.count)
        .sum();
    let profiled_tokens: u64 = comparisons
        .iter()
        .map(|comparison| comparison.profiled.input_tokens.count)
        .sum();
    AggregateReduction {
        tasks: comparisons.len() as u64,
        full_context_tokens,
        profiled_tokens,
        reduction: measure_reduction(full_context_tokens, profiled_tokens),
    }
}

fn total_retention(retentions: &[&Retention]) -> RetentionTotals {
    RetentionTotals {
        required: retentions.iter().map(|retention| retention.required).sum(),
        retained: retentions.iter().map(|retention| retention.retained).sum(),
    }
}

fn profiled_audits(comparisons: &[TaskComparison]) -> Vec<&ContextAudit> {
    comparisons
        .iter()
        .filter_map(|comparison| comparison.profiled.audit.as_ref())
        .collect()
}

fn assess(comparisons: &[TaskComparison]) -> Acceptance {
    let audits = profiled_audits(comparisons);
    Acceptance {
        zero_lost_mandatory: audits.iter().all(|audit| audit.mandatory.lost.is_empty()),
        zero_role_changes: audits.iter().all(|audit| audit.role_changes.is_empty()),
        zero_content_changes: audits.iter().all(|audit| audit.content_changes.is_empty()),
        order_and_trust_preserved: audits
            .iter()
            .all(|audit| audit.order_violations.is_empty() && audit.trust_violations.is_empty()),
        citation_integrity: audits.iter().all(|audit| {
            audit.citations.unresolved.is_empty() && audit.citations.misattributed.is_empty()
        }),
        valid_token_budgets: audits
            .iter()
            .all(|audit| audit.budget.matches_receipt && audit.budget.within_capacity),
        expected_outcomes: comparisons
            .iter()
            .all(|comparison| comparison.profiled.outcome == comparison.expected_outcome),
    }
}
