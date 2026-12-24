use serde::{Deserialize, Serialize};

use super::{
    ContextRequest, CounterIdentity, Outcome, PrefixReuse, Strategy, TokenCount, UnmeasuredMetric,
};

pub const TASK_SCHEMA: &str = "context_profiler.task.v1";
pub const COMPARISON_SCHEMA: &str = "context_profiler.comparison.v1";

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComparisonTask {
    pub schema: String,
    pub task_id: String,
    pub description: String,
    pub expected_outcome: Outcome,
    #[serde(default)]
    pub facts: Vec<Fact>,
    pub request: ContextRequest,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub previous_request: Option<ContextRequest>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fact {
    pub fact_id: String,
    pub text: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComparisonReport {
    pub schema: String,
    pub tool_version: String,
    pub evidence_class: EvidenceClass,
    pub counter: CounterIdentity,
    pub tasks: Vec<TaskComparison>,
    pub summary: ComparisonSummary,
    pub acceptance: Acceptance,
    pub unmeasured: Vec<UnmeasuredMetric>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EvidenceClass {
    Simulated,
    LiveInference,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TaskComparison {
    pub task_id: String,
    pub expected_outcome: Outcome,
    pub full_context: StrategyMetrics,
    pub profiled: StrategyMetrics,
    pub token_reduction: Option<TokenReduction>,
    pub failures: Vec<Failure>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StrategyMetrics {
    pub outcome: Outcome,
    pub receipt_sha256: String,
    pub input_tokens: TokenCount,
    pub charged_input_tokens: u64,
    pub input_capacity_tokens: u64,
    pub audit: Option<ContextAudit>,
    pub facts: Option<Retention>,
    pub prefix_reuse: Option<PrefixReuse>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Retention {
    pub required: u64,
    pub retained: u64,
    pub lost: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContextAudit {
    pub mandatory: Retention,
    pub role_changes: Vec<String>,
    pub content_changes: Vec<String>,
    pub order_violations: Vec<String>,
    pub trust_violations: Vec<String>,
    pub citations: CitationAudit,
    pub budget: BudgetAudit,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CitationAudit {
    pub references: u64,
    pub unresolved: Vec<String>,
    pub misattributed: Vec<String>,
    pub sources_available: u64,
    pub sources_retained: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BudgetAudit {
    pub recounted_charged_tokens: u64,
    pub matches_receipt: bool,
    pub within_capacity: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenReduction {
    pub tokens: i64,
    pub ppm: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Failure {
    pub strategy: Strategy,
    pub code: FailureCode,
    pub detail: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FailureCode {
    OverBudget,
    Blocked,
    UnexpectedOutcome,
    FactLost,
    AuditViolation,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComparisonSummary {
    pub tasks: u64,
    pub profiled_assembled: u64,
    pub profiled_blocked: u64,
    pub full_context_over_budget: u64,
    pub reduction_all: AggregateReduction,
    pub reduction_feasible_baseline: AggregateReduction,
    pub mandatory: RetentionTotals,
    pub citations: RetentionTotals,
    pub facts: RetentionTotals,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AggregateReduction {
    pub tasks: u64,
    pub full_context_tokens: u64,
    pub profiled_tokens: u64,
    pub reduction: Option<TokenReduction>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RetentionTotals {
    pub required: u64,
    pub retained: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Acceptance {
    pub zero_lost_mandatory: bool,
    pub zero_role_changes: bool,
    pub zero_content_changes: bool,
    pub order_and_trust_preserved: bool,
    pub citation_integrity: bool,
    pub valid_token_budgets: bool,
    pub expected_outcomes: bool,
}

impl Acceptance {
    pub fn passed(&self) -> bool {
        self.zero_lost_mandatory
            && self.zero_role_changes
            && self.zero_content_changes
            && self.order_and_trust_preserved
            && self.citation_integrity
            && self.valid_token_budgets
            && self.expected_outcomes
    }
}
