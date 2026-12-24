use std::cmp::Ordering;
use std::collections::{BTreeMap, BTreeSet};

use crate::contract::{Outcome, Policy, Ranking, Reason, SelectionRecord, PPM};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BudgetUnit {
    pub unit_index: usize,
    pub mandatory: bool,
    pub utility_ppm: u64,
    pub charged_tokens: u64,
    pub turn: u64,
    pub requires: BTreeSet<usize>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Allocation {
    pub outcome: Outcome,
    pub reasons: BTreeMap<usize, Reason>,
    pub mandatory_charged_tokens: u64,
    pub optional_charged_tokens: u64,
    pub selection: Option<SelectionRecord>,
}

pub fn admit_everything(units: &[BudgetUnit], capacity_tokens: u64) -> Allocation {
    let total: u64 = units.iter().map(|unit| unit.charged_tokens).sum();
    let mandatory: u64 = units
        .iter()
        .filter(|unit| unit.mandatory)
        .map(|unit| unit.charged_tokens)
        .sum();
    Allocation {
        outcome: if total > capacity_tokens {
            Outcome::OverBudget
        } else {
            Outcome::Assembled
        },
        reasons: units
            .iter()
            .map(|unit| (unit.unit_index, Reason::FullContext))
            .collect(),
        mandatory_charged_tokens: mandatory,
        optional_charged_tokens: total - mandatory,
        selection: None,
    }
}

pub fn allocate(units: &[BudgetUnit], capacity_tokens: u64, policy: &Policy) -> Allocation {
    let charges: BTreeMap<usize, u64> = units
        .iter()
        .map(|unit| (unit.unit_index, unit.charged_tokens))
        .collect();
    let mut reasons: BTreeMap<usize, Reason> = BTreeMap::new();
    for unit in units.iter().filter(|unit| unit.mandatory) {
        reasons.insert(unit.unit_index, Reason::Mandatory);
        for required in &unit.requires {
            reasons.entry(*required).or_insert(Reason::CitedByRetained);
        }
    }
    let mandatory_charged_tokens: u64 = reasons
        .keys()
        .map(|unit_index| charges[unit_index])
        .sum();
    let optional: Vec<&BudgetUnit> = units
        .iter()
        .filter(|unit| !reasons.contains_key(&unit.unit_index))
        .collect();
    if mandatory_charged_tokens > capacity_tokens {
        for unit in optional {
            reasons.insert(unit.unit_index, Reason::NotEvaluated);
        }
        return Allocation {
            outcome: Outcome::Blocked,
            reasons,
            mandatory_charged_tokens,
            optional_charged_tokens: 0,
            selection: None,
        };
    }

    let residual = capacity_tokens - mandatory_charged_tokens;
    let threshold = policy.minimum_utility_ppm.max(1);
    let mut eligible: Vec<&BudgetUnit> = optional
        .iter()
        .copied()
        .filter(|unit| unit.utility_ppm >= threshold)
        .collect();
    eligible.sort_by(|left, right| compare_rank(policy.ranking, left, right));
    let mut remaining = residual;
    for unit in &eligible {
        if reasons.contains_key(&unit.unit_index) {
            continue;
        }
        let missing: Vec<usize> = unit
            .requires
            .iter()
            .copied()
            .filter(|required| !reasons.contains_key(required))
            .collect();
        let required_tokens: u64 = missing.iter().map(|required| charges[required]).sum();
        let cost = unit.charged_tokens + required_tokens;
        if cost <= remaining {
            remaining -= cost;
            reasons.insert(unit.unit_index, Reason::Selected);
            for required in missing {
                reasons.insert(required, Reason::CitedByRetained);
            }
        }
    }

    let admitted: Vec<&BudgetUnit> = eligible
        .iter()
        .copied()
        .filter(|unit| reasons.contains_key(&unit.unit_index))
        .collect();
    let admitted_utility_ppm: u64 = admitted.iter().map(|unit| unit.utility_ppm).sum();
    let utility_upper_bound_ppm = fractional_upper_bound(&eligible, residual);
    let selection = SelectionRecord {
        ranking: policy.ranking,
        minimum_utility_ppm: policy.minimum_utility_ppm,
        eligible_units: eligible.len() as u64,
        admitted_units: admitted.len() as u64,
        admitted_utility_ppm,
        utility_upper_bound_ppm,
        maximum_gap_ppm: PPM * (utility_upper_bound_ppm - admitted_utility_ppm)
            / utility_upper_bound_ppm.max(1),
    };
    for unit in optional {
        let reason = if unit.utility_ppm < threshold {
            Reason::BelowMinimumUtility
        } else {
            Reason::BudgetExhausted
        };
        reasons.entry(unit.unit_index).or_insert(reason);
    }
    Allocation {
        outcome: Outcome::Assembled,
        reasons,
        mandatory_charged_tokens,
        optional_charged_tokens: residual - remaining,
        selection: Some(selection),
    }
}

pub fn fractional_upper_bound(units: &[&BudgetUnit], capacity_tokens: u64) -> u64 {
    let mut ranked = units.to_vec();
    ranked.sort_by(|left, right| compare_rank(Ranking::Density, left, right));
    let mut remaining = capacity_tokens;
    let mut utility = 0;
    for unit in ranked {
        if unit.charged_tokens > remaining {
            return utility + unit.utility_ppm * remaining / unit.charged_tokens;
        }
        remaining -= unit.charged_tokens;
        utility += unit.utility_ppm;
    }
    utility
}

fn compare_rank(ranking: Ranking, left: &BudgetUnit, right: &BudgetUnit) -> Ordering {
    let left_density = left.utility_ppm * right.charged_tokens;
    let right_density = right.utility_ppm * left.charged_tokens;
    let by_density = right_density.cmp(&left_density);
    let by_utility = right.utility_ppm.cmp(&left.utility_ppm);
    let primary = match ranking {
        Ranking::Density => by_density.then(by_utility),
        Ranking::Relevance => by_utility.then(by_density),
    };
    primary
        .then(right.turn.cmp(&left.turn))
        .then(left.unit_index.cmp(&right.unit_index))
}
