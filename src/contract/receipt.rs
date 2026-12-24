use serde::{Deserialize, Serialize};

use super::{ContentReference, Framing, ItemKind, Provenance, Ranking, Role, Trust};

pub const RECEIPT_SCHEMA: &str = "context_profiler.receipt.v1";

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub schema: String,
    pub tool_version: String,
    pub request_id: String,
    pub request_sha256: String,
    pub strategy: Strategy,
    pub outcome: Outcome,
    pub counter: CounterIdentity,
    pub budget: BudgetRecord,
    pub selection: Option<SelectionRecord>,
    pub items: Vec<ItemRecord>,
    pub prefix: Option<PrefixRecord>,
    pub context_sha256: Option<String>,
    pub notices: Vec<Notice>,
    pub unmeasured: Vec<UnmeasuredMetric>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Strategy {
    FullContext,
    Profiled,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Assembled,
    OverBudget,
    Blocked,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterIdentity {
    pub name: String,
    pub model: Option<String>,
    pub exactness: Exactness,
    pub parameters: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Exactness {
    Exact,
    Approximate,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCount {
    pub count: u64,
    pub exactness: Exactness,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BudgetRecord {
    pub context_window_tokens: u64,
    pub output_reserve_tokens: u64,
    pub input_capacity_tokens: u64,
    pub framing: Framing,
    pub applied_margin_ppm: u64,
    pub input_tokens: TokenCount,
    pub mandatory_charged_tokens: u64,
    pub optional_charged_tokens: u64,
    pub charged_input_tokens: u64,
    pub unused_input_tokens: u64,
    pub deficit_tokens: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelectionRecord {
    pub ranking: Ranking,
    pub minimum_utility_ppm: u64,
    pub eligible_units: u64,
    pub admitted_units: u64,
    pub admitted_utility_ppm: u64,
    pub utility_upper_bound_ppm: u64,
    pub maximum_gap_ppm: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ItemRecord {
    pub id: String,
    pub kind: ItemKind,
    pub role: Role,
    pub provenance: Provenance,
    pub trust: Trust,
    pub turn: u64,
    pub mandatory: bool,
    pub content: ContentReference,
    pub tokens: TokenCount,
    pub charged_tokens: u64,
    pub recency_ppm: u64,
    pub relevance: Option<Relevance>,
    pub utility_ppm: Option<u64>,
    pub decision: Decision,
    pub reason: Reason,
    pub related_ids: Vec<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Relevance {
    pub ppm: u64,
    pub basis: RelevanceBasis,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RelevanceBasis {
    Supplied,
    Lexical,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Decision {
    Retained,
    Excluded,
    Withheld,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Mandatory,
    MandatoryTurn,
    CitedByRetained,
    Selected,
    FullContext,
    Superseded,
    Duplicate,
    BelowMinimumUtility,
    BudgetExhausted,
    NotEvaluated,
}

impl Reason {
    pub fn admits(self) -> bool {
        matches!(
            self,
            Reason::Mandatory
                | Reason::MandatoryTurn
                | Reason::CitedByRetained
                | Reason::Selected
                | Reason::FullContext
        )
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrefixRecord {
    pub segments: Vec<PrefixSegment>,
    pub stable_segments: u64,
    pub stable_tokens: u64,
    pub stable_sha256: Option<String>,
    pub reuse: Option<PrefixReuse>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrefixSegment {
    pub item_id: String,
    pub chain_sha256: String,
    pub tokens: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrefixReuse {
    pub previous_request_id: String,
    pub reusable_segments: u64,
    pub reusable_tokens: u64,
    pub remaining_tokens: u64,
    pub cache_hit: MeasurementStatus,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum MeasurementStatus {
    Measured,
    NotMeasured,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Notice {
    pub code: NoticeCode,
    pub item_ids: Vec<String>,
    pub detail: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum NoticeCode {
    ApproximateTokenCounts,
    AssumedFraming,
    CounterModelMismatch,
    MixedRelevanceBases,
    SupersededItemRetained,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnmeasuredMetric {
    pub metric: String,
    pub reason: String,
}
