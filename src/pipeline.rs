use std::collections::{BTreeMap, BTreeSet};

use crate::assembly::{assemble_context, render_item};
use crate::budget::{admit_everything, allocate, Allocation, BudgetUnit};
use crate::compaction::{build_units, compact, unit_items, Compaction, Unit, UnitKind};
use crate::contract::{
    AssembledContext, BudgetRecord, Decision, Exactness, FramingBasis, ItemRecord, Notice,
    NoticeCode, Outcome, PrefixRecord, Reason, Receipt, RelevanceBasis, Strategy, TokenCount,
    UnmeasuredMetric, RECEIPT_SCHEMA,
};
use crate::encoding::json_sha256;
use crate::error::ProfilerError;
use crate::ingestion::NormalizedRequest;
use crate::measurement::{Measurement, TokenCounter, TokenMeter};
use crate::prefix::analyze_prefix;
use crate::relevance::{score_units, UnitScore};

pub const TOOL_VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Profile {
    pub receipt: Receipt,
    pub context: Option<AssembledContext>,
}

struct Evaluation<'a> {
    request: &'a NormalizedRequest,
    units: Vec<Unit>,
    compaction: Compaction,
    measurements: Vec<Measurement>,
    scores: Vec<UnitScore>,
    allocation: Allocation,
}

pub fn run_strategy(
    strategy: Strategy,
    request: &NormalizedRequest,
    counter: &dyn TokenCounter,
    previous: Option<&Receipt>,
) -> Result<Profile, ProfilerError> {
    let units = build_units(request);
    let compaction = match strategy {
        Strategy::FullContext => Compaction::identity(request, &units),
        Strategy::Profiled => compact(request, &units),
    };
    let rendered = render_items(request, &units, &compaction);
    let mut meter = TokenMeter::new(counter, &request.model, &request.policy);
    let measurements = rendered
        .iter()
        .map(|text| meter.measure(text))
        .collect::<Result<Vec<Measurement>, ProfilerError>>()?;
    let scores = score_units(request, &units, &compaction.exclusions);
    let candidates = budget_units(request, &units, &compaction, &measurements, &scores);
    let framing = request.model.framing;
    let capacity = request.input_capacity_tokens() - framing.tokens_per_request;
    let allocation = match strategy {
        Strategy::FullContext => admit_everything(&candidates, capacity),
        Strategy::Profiled => allocate(&candidates, capacity, &request.policy),
    };
    let evaluation = Evaluation {
        request,
        units,
        compaction,
        measurements,
        scores,
        allocation,
    };
    let context = evaluation.assemble(&rendered);
    let context_sha256 = context
        .as_ref()
        .map(|context| json_sha256("assembled context", context))
        .transpose()?;
    let prefix = context
        .as_ref()
        .map(|context| evaluation.analyze_prefix(context, previous));
    let records = evaluation.describe_items(strategy);
    let receipt = Receipt {
        schema: RECEIPT_SCHEMA.to_owned(),
        tool_version: TOOL_VERSION.to_owned(),
        request_id: request.request_id.clone(),
        request_sha256: request.sha256.clone(),
        strategy,
        outcome: evaluation.allocation.outcome,
        counter: counter.identity().clone(),
        budget: evaluation.describe_budget(&meter),
        selection: evaluation.allocation.selection.clone(),
        notices: evaluation.collect_notices(counter, &meter, &records),
        items: records,
        prefix,
        context_sha256,
        unmeasured: unmeasured_metrics(),
    };
    Ok(Profile { receipt, context })
}

pub fn unmeasured_metrics() -> Vec<UnmeasuredMetric> {
    [
        ("answer_quality", "requires model evaluation"),
        ("cache_hit", "requires inference server cache telemetry"),
        ("inference_latency", "requires live inference"),
        ("rendered_context_tokens", "totals sum isolated-segment counts and assumed framing; no rendered prompt is measured"),
    ]
    .into_iter()
    .map(|(metric, reason)| UnmeasuredMetric {
        metric: metric.to_owned(),
        reason: reason.to_owned(),
    })
    .collect()
}

fn render_items(
    request: &NormalizedRequest,
    units: &[Unit],
    compaction: &Compaction,
) -> Vec<String> {
    let mut rendered = vec![String::new(); request.items.len()];
    for (unit_index, unit) in units.iter().enumerate() {
        for item_index in &unit.item_indices {
            let item = &request.items[*item_index];
            let source_ids = compaction.carried_source_ids(item, unit_index);
            rendered[*item_index] = render_item(item, &source_ids);
        }
    }
    rendered
}

fn budget_units(
    request: &NormalizedRequest,
    units: &[Unit],
    compaction: &Compaction,
    measurements: &[Measurement],
    scores: &[UnitScore],
) -> Vec<BudgetUnit> {
    units
        .iter()
        .enumerate()
        .filter(|(unit_index, _)| !compaction.exclusions.contains_key(unit_index))
        .map(|(unit_index, unit)| BudgetUnit {
            unit_index,
            mandatory: unit.mandatory,
            utility_ppm: scores[unit_index].utility_ppm.unwrap_or(0),
            charged_tokens: unit
                .item_indices
                .iter()
                .map(|item_index| measurements[*item_index].charged_tokens)
                .sum(),
            turn: unit.turn,
            requires: unit_items(request, unit)
                .into_iter()
                .flat_map(|item| &item.cites)
                .filter_map(|source_id| compaction.source_carriers.get(source_id).copied())
                .collect(),
        })
        .collect()
}

impl Evaluation<'_> {
    fn assemble(&self, rendered: &[String]) -> Option<AssembledContext> {
        if self.allocation.outcome == Outcome::Blocked {
            return None;
        }
        Some(assemble_context(
            self.request,
            &self.units,
            &self.compaction,
            rendered,
            &self.allocation.reasons,
        ))
    }

    fn admitted_units(&self) -> Vec<&Unit> {
        self.units
            .iter()
            .enumerate()
            .filter(|(unit_index, _)| {
                self.allocation
                    .reasons
                    .get(unit_index)
                    .is_some_and(|reason| reason.admits())
            })
            .map(|(_, unit)| unit)
            .collect()
    }

    fn analyze_prefix(
        &self,
        context: &AssembledContext,
        previous: Option<&Receipt>,
    ) -> PrefixRecord {
        let admitted = self.admitted_units();
        let framed_tokens: Vec<u64> = admitted
            .iter()
            .flat_map(|unit| &unit.item_indices)
            .map(|item_index| self.measurements[*item_index].framed_tokens)
            .collect();
        let stable_segments = admitted
            .iter()
            .filter(|unit| matches!(unit.kind, UnitKind::Instruction | UnitKind::ToolSchema))
            .count();
        analyze_prefix(
            &self.request.model.name,
            &context.messages,
            &framed_tokens,
            stable_segments,
            previous,
        )
    }

    fn describe_budget(&self, meter: &TokenMeter) -> BudgetRecord {
        let request = self.request;
        let framing = request.model.framing;
        let capacity = request.input_capacity_tokens();
        let content_tokens: u64 = self
            .admitted_units()
            .iter()
            .flat_map(|unit| &unit.item_indices)
            .map(|item_index| self.measurements[*item_index].framed_tokens)
            .sum();
        let charged = framing.tokens_per_request
            + self.allocation.mandatory_charged_tokens
            + self.allocation.optional_charged_tokens;
        let exactness = match framing.basis {
            FramingBasis::Measured => meter.exactness(),
            FramingBasis::Assumed => Exactness::Approximate,
        };
        BudgetRecord {
            context_window_tokens: request.model.context_window_tokens,
            output_reserve_tokens: request.output_reserve_tokens,
            input_capacity_tokens: capacity,
            framing,
            applied_margin_ppm: meter.margin_ppm(),
            input_tokens: TokenCount {
                count: framing.tokens_per_request + content_tokens,
                exactness,
            },
            mandatory_charged_tokens: self.allocation.mandatory_charged_tokens,
            optional_charged_tokens: self.allocation.optional_charged_tokens,
            charged_input_tokens: charged,
            unused_input_tokens: capacity.saturating_sub(charged),
            deficit_tokens: charged.saturating_sub(capacity),
        }
    }

    fn describe_items(&self, strategy: Strategy) -> Vec<ItemRecord> {
        let mut records: BTreeMap<usize, ItemRecord> = BTreeMap::new();
        for (unit_index, unit) in self.units.iter().enumerate() {
            let score = self.scores[unit_index];
            let (decision, unit_reason, related_ids) = self.judge_unit(unit_index);
            for item_index in &unit.item_indices {
                let item = &self.request.items[*item_index];
                let measurement = self.measurements[*item_index];
                let reason = if unit_reason == Reason::Mandatory && !item.mandatory {
                    Reason::MandatoryTurn
                } else {
                    unit_reason
                };
                records.insert(
                    *item_index,
                    ItemRecord {
                        id: item.id.clone(),
                        kind: item.kind,
                        role: item.role,
                        provenance: item.provenance.clone(),
                        trust: item.trust,
                        turn: item.turn,
                        mandatory: item.mandatory,
                        content: item.content.clone(),
                        tokens: measurement.tokens,
                        charged_tokens: measurement.charged_tokens,
                        recency_ppm: score.recency_ppm,
                        relevance: score.relevance.filter(|_| strategy == Strategy::Profiled),
                        utility_ppm: score.utility_ppm.filter(|_| strategy == Strategy::Profiled),
                        decision,
                        reason,
                        related_ids: related_ids.clone(),
                    },
                );
            }
        }
        records.into_values().collect()
    }

    fn judge_unit(&self, unit_index: usize) -> (Decision, Reason, Vec<String>) {
        if let Some(exclusion) = self.compaction.exclusions.get(&unit_index) {
            return (
                Decision::Excluded,
                exclusion.reason,
                exclusion.related_ids.clone(),
            );
        }
        let reason = self.allocation.reasons[&unit_index];
        let decision = if self.allocation.outcome == Outcome::Blocked {
            Decision::Withheld
        } else if reason.admits() {
            Decision::Retained
        } else {
            Decision::Excluded
        };
        let related_ids = if reason == Reason::CitedByRetained {
            self.citing_item_ids(unit_index)
        } else {
            Vec::new()
        };
        (decision, reason, related_ids)
    }

    fn citing_item_ids(&self, carrier: usize) -> Vec<String> {
        let carriers = &self.compaction.source_carriers;
        self.admitted_units()
            .into_iter()
            .flat_map(|unit| unit_items(self.request, unit))
            .filter(|item| {
                item.cites
                    .iter()
                    .any(|source_id| carriers.get(source_id) == Some(&carrier))
            })
            .map(|item| item.id.clone())
            .collect()
    }

    fn collect_notices(
        &self,
        counter: &dyn TokenCounter,
        meter: &TokenMeter,
        records: &[ItemRecord],
    ) -> Vec<Notice> {
        let mut notices = Vec::new();
        if meter.exactness() == Exactness::Approximate {
            notices.push(Notice {
                code: NoticeCode::ApproximateTokenCounts,
                item_ids: Vec::new(),
                detail: format!(
                    "token counts are estimates charged with a margin of {} ppm",
                    meter.margin_ppm()
                ),
            });
        }
        if self.request.model.framing.basis == FramingBasis::Assumed {
            notices.push(Notice {
                code: NoticeCode::AssumedFraming,
                item_ids: Vec::new(),
                detail: "chat template framing is assumed, not measured".to_owned(),
            });
        }
        if let Some(counter_model) = &counter.identity().model {
            if *counter_model != self.request.model.name {
                notices.push(Notice {
                    code: NoticeCode::CounterModelMismatch,
                    item_ids: Vec::new(),
                    detail: format!(
                        "counts come from `{counter_model}`, request targets `{}`",
                        self.request.model.name
                    ),
                });
            }
        }
        let bases: Vec<RelevanceBasis> = records
            .iter()
            .filter_map(|record| record.relevance.map(|relevance| relevance.basis))
            .collect();
        if bases.contains(&RelevanceBasis::Supplied) && bases.contains(&RelevanceBasis::Lexical) {
            notices.push(Notice {
                code: NoticeCode::MixedRelevanceBases,
                item_ids: Vec::new(),
                detail: "supplied and lexical relevance scores were ranked together".to_owned(),
            });
        }
        let superseded: BTreeSet<&String> = self
            .request
            .items
            .iter()
            .flat_map(|item| &item.supersedes)
            .collect();
        let retained: Vec<String> = records
            .iter()
            .filter(|record| record.decision == Decision::Retained)
            .filter(|record| superseded.contains(&record.id))
            .map(|record| record.id.clone())
            .collect();
        if !retained.is_empty() {
            notices.push(Notice {
                code: NoticeCode::SupersededItemRetained,
                item_ids: retained,
                detail: "superseded items remain in the context".to_owned(),
            });
        }
        notices
    }
}
