use std::collections::{BTreeMap, BTreeSet};

use crate::compaction::{unit_items, Exclusion, Unit, UnitKind};
use crate::contract::{ItemKind, Relevance, RelevanceBasis, PPM};
use crate::ingestion::NormalizedRequest;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct UnitScore {
    pub recency_ppm: u64,
    pub relevance: Option<Relevance>,
    pub utility_ppm: Option<u64>,
}

pub fn score_units(
    request: &NormalizedRequest,
    units: &[Unit],
    excluded: &BTreeMap<usize, Exclusion>,
) -> Vec<UnitScore> {
    let query: BTreeSet<String> = request
        .items
        .iter()
        .filter(|item| item.kind == ItemKind::CurrentRequest)
        .flat_map(|item| extract_terms(&item.text))
        .collect();
    let mut documents: BTreeMap<usize, BTreeSet<String>> = BTreeMap::new();
    for (unit_index, unit) in units.iter().enumerate() {
        if is_ranked(unit.kind) && !excluded.contains_key(&unit_index) {
            let terms = unit_items(request, unit)
                .into_iter()
                .flat_map(|item| extract_terms(&item.text))
                .collect();
            documents.insert(unit_index, terms);
        }
    }
    let lexical = lexical_relevance(&query, &documents);
    units
        .iter()
        .enumerate()
        .map(|(unit_index, unit)| {
            let age = request.current_turn - unit.turn;
            let recency_ppm = recency(age, request.policy.recency_half_life_turns);
            let relevance = lexical
                .get(&unit_index)
                .map(|ppm| resolve_relevance(unit.supplied_relevance_ppm, *ppm));
            let utility_ppm = relevance.map(|relevance| match unit.kind {
                UnitKind::History => relevance.ppm.max(recency_ppm),
                _ => relevance.ppm,
            });
            UnitScore {
                recency_ppm,
                relevance,
                utility_ppm,
            }
        })
        .collect()
}

pub fn extract_terms(text: &str) -> BTreeSet<String> {
    text.split(|character: char| !character.is_alphanumeric())
        .filter(|term| !term.is_empty())
        .map(str::to_lowercase)
        .collect()
}

pub fn recency(age: u64, half_life: u64) -> u64 {
    PPM * half_life / half_life.saturating_add(age)
}

pub fn lexical_relevance(
    query: &BTreeSet<String>,
    documents: &BTreeMap<usize, BTreeSet<String>>,
) -> BTreeMap<usize, u64> {
    let mut weights: BTreeMap<&str, u64> = BTreeMap::new();
    for term in query {
        let frequency = documents
            .values()
            .filter(|document| document.contains(term))
            .count() as u64;
        if let Some(weight) = PPM.checked_div(frequency) {
            weights.insert(term.as_str(), weight);
        }
    }
    let total: u64 = weights.values().sum();
    let mut relevance = BTreeMap::new();
    for (document_index, document) in documents {
        let mut matched = 0;
        for (term, weight) in &weights {
            if document.contains(*term) {
                matched += *weight;
            }
        }
        relevance.insert(*document_index, PPM * matched / total.max(1));
    }
    relevance
}

fn is_ranked(kind: UnitKind) -> bool {
    matches!(
        kind,
        UnitKind::ToolSchema | UnitKind::History | UnitKind::Evidence
    )
}

fn resolve_relevance(supplied_ppm: Option<u64>, lexical_ppm: u64) -> Relevance {
    match supplied_ppm {
        Some(ppm) => Relevance {
            ppm,
            basis: RelevanceBasis::Supplied,
        },
        None => Relevance {
            ppm: lexical_ppm,
            basis: RelevanceBasis::Lexical,
        },
    }
}
