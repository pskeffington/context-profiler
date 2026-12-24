use context_profiler::budget::{allocate, fractional_upper_bound, BudgetUnit};
use context_profiler::compaction::canonical_text;
use context_profiler::contract::{Message, Outcome, Policy, Reason, Role, Trust};
use context_profiler::prefix::hash_chain;
use context_profiler::relevance::{extract_terms, recency};
use std::collections::BTreeSet;

fn unit(index: usize, charge: u64, utility: u64, mandatory: bool) -> BudgetUnit {
    BudgetUnit {
        unit_index: index,
        mandatory,
        utility_ppm: utility,
        charged_tokens: charge,
        turn: 0,
        requires: BTreeSet::new(),
    }
}

fn message(content: &str, role: Role) -> Message {
    Message {
        item_id: "item".to_owned(),
        role,
        trust: Trust::Trusted,
        source_ids: Vec::new(),
        content: content.to_owned(),
    }
}

#[test]
fn fractional_bound_matches_worked_examples() {
    let units = [
        unit(0, 2, 10, false),
        unit(1, 3, 9, false),
        unit(2, 4, 4, false),
    ];
    let refs: Vec<&BudgetUnit> = units.iter().collect();
    assert_eq!(fractional_upper_bound(&refs, 0), 0);
    assert_eq!(fractional_upper_bound(&refs, 4), 16);
    assert_eq!(fractional_upper_bound(&refs, 5), 19);
    assert_eq!(fractional_upper_bound(&refs, 9), 23);
}

#[test]
fn exact_capacity_admits_mandatory_and_blocks_one_token_less() {
    let units = [
        unit(0, 12, 0, true),
        unit(1, 12, 0, true),
        unit(2, 5, 300_000, false),
    ];
    let fits = allocate(&units, 24, &Policy::default());
    assert_eq!(fits.outcome, Outcome::Assembled);
    assert_eq!(fits.reasons.get(&2), Some(&Reason::BudgetExhausted));
    let blocked = allocate(&units, 23, &Policy::default());
    assert_eq!(blocked.outcome, Outcome::Blocked);
}

#[test]
fn zero_utility_units_are_excluded_even_with_spare_capacity() {
    let units = [
        unit(0, 4, 0, true),
        unit(1, 4, 0, false),
        unit(2, 4, 500_000, false),
    ];
    let allocation = allocate(&units, 100, &Policy::default());
    assert_eq!(
        allocation.reasons.get(&1),
        Some(&Reason::BelowMinimumUtility)
    );
    assert_eq!(allocation.reasons.get(&2), Some(&Reason::Selected));
}

#[test]
fn recency_follows_the_hyperbolic_half_life() {
    assert_eq!(recency(0, 4), 1_000_000);
    assert_eq!(recency(2, 4), 666_666);
    assert_eq!(recency(4, 4), 500_000);
}

#[test]
fn canonical_text_ignores_line_endings_and_edge_blank_lines() {
    assert_eq!(canonical_text("a  \r\nb\n\n"), canonical_text("a\nb"));
    assert_eq!(canonical_text("a\n\nb"), "a\n\nb");
}

#[test]
fn terms_are_lowercase_alphanumeric_runs() {
    let terms: BTreeSet<String> = extract_terms("What is the Cache-latency?");
    let expected: BTreeSet<String> = ["what", "is", "the", "cache", "latency"]
        .iter()
        .map(|term| term.to_string())
        .collect();
    assert_eq!(terms, expected);
}

#[test]
fn hash_chain_depends_on_model_role_and_content() {
    let base = vec![message("alpha", Role::System), message("beta", Role::User)];
    let same = hash_chain("model-a", &base);
    assert_eq!(same, hash_chain("model-a", &base));
    assert_ne!(same, hash_chain("model-b", &base));
    let changed_role = vec![
        message("alpha", Role::System),
        message("beta", Role::Assistant),
    ];
    assert_ne!(same[1], hash_chain("model-a", &changed_role)[1]);
    assert_eq!(same[0], hash_chain("model-a", &base[..1])[0]);
}
