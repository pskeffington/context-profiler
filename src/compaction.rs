use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet};

use crate::contract::{ContextItem, ItemKind, Reason, Role};
use crate::ingestion::NormalizedRequest;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum UnitKind {
    Instruction,
    ToolSchema,
    History,
    Evidence,
    CurrentTurn,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Unit {
    pub kind: UnitKind,
    pub item_indices: Vec<usize>,
    pub turn: u64,
    pub mandatory: bool,
    pub supplied_relevance_ppm: Option<u64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Exclusion {
    pub reason: Reason,
    pub related_ids: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Compaction {
    pub exclusions: BTreeMap<usize, Exclusion>,
    pub source_carriers: BTreeMap<String, usize>,
}

type ContentKey = (UnitKind, Vec<(Role, String, Vec<String>)>);

impl Compaction {
    pub fn identity(request: &NormalizedRequest, units: &[Unit]) -> Self {
        Self {
            exclusions: BTreeMap::new(),
            source_carriers: own_sources(request, units),
        }
    }

    pub fn carried_source_ids(&self, item: &ContextItem, unit_index: usize) -> Vec<String> {
        let Some(own) = &item.provenance.source_id else {
            return Vec::new();
        };
        let mut carried = vec![own.clone()];
        for (source_id, carrier) in &self.source_carriers {
            if *carrier == unit_index && source_id != own {
                carried.push(source_id.clone());
            }
        }
        carried
    }
}

pub fn build_units(request: &NormalizedRequest) -> Vec<Unit> {
    let mut units: Vec<Unit> = Vec::new();
    let mut unit_by_turn: BTreeMap<u64, usize> = BTreeMap::new();
    for (item_index, item) in request.items.iter().enumerate() {
        let kind = classify_unit(item, request.current_turn);
        let grouped = matches!(kind, UnitKind::History | UnitKind::CurrentTurn);
        let existing = unit_by_turn.get(&item.turn).copied();
        match existing {
            Some(unit_index) if grouped => {
                let unit = &mut units[unit_index];
                unit.item_indices.push(item_index);
                unit.mandatory |= item.mandatory;
                unit.supplied_relevance_ppm = unit.supplied_relevance_ppm.max(item.relevance_ppm);
            }
            _ => {
                if grouped {
                    unit_by_turn.insert(item.turn, units.len());
                }
                units.push(Unit {
                    kind,
                    item_indices: vec![item_index],
                    turn: item.turn,
                    mandatory: item.mandatory,
                    supplied_relevance_ppm: item.relevance_ppm,
                });
            }
        }
    }
    units.sort_by_key(|unit| (unit.kind, unit.item_indices[0]));
    units
}

pub fn unit_items<'a>(request: &'a NormalizedRequest, unit: &Unit) -> Vec<&'a ContextItem> {
    unit.item_indices
        .iter()
        .map(|item_index| &request.items[*item_index])
        .collect()
}

pub fn compact(request: &NormalizedRequest, units: &[Unit]) -> Compaction {
    let mut exclusions = find_superseded(request, units);
    let representatives = find_duplicates(request, units, &exclusions);
    let source_carriers = own_sources(request, units)
        .into_iter()
        .filter(|(_, unit_index)| !exclusions.contains_key(unit_index))
        .map(|(source_id, unit_index)| {
            let carrier = representatives.get(&unit_index).copied();
            (source_id, carrier.unwrap_or(unit_index))
        })
        .collect();
    for (duplicate, representative) in representatives {
        exclusions.insert(
            duplicate,
            Exclusion {
                reason: Reason::Duplicate,
                related_ids: item_ids(request, &units[representative]),
            },
        );
    }
    Compaction {
        exclusions,
        source_carriers,
    }
}

pub fn canonical_text(text: &str) -> String {
    let lines: Vec<&str> = text.lines().map(str::trim_end).collect();
    lines.join("\n").trim_matches('\n').to_owned()
}

fn classify_unit(item: &ContextItem, current_turn: u64) -> UnitKind {
    match item.kind {
        ItemKind::SystemInstruction => UnitKind::Instruction,
        ItemKind::ToolSchema => UnitKind::ToolSchema,
        ItemKind::Evidence => UnitKind::Evidence,
        ItemKind::CurrentRequest => UnitKind::CurrentTurn,
        ItemKind::Conversation if item.turn == current_turn => UnitKind::CurrentTurn,
        ItemKind::Conversation => UnitKind::History,
    }
}

fn own_sources(request: &NormalizedRequest, units: &[Unit]) -> BTreeMap<String, usize> {
    let mut sources = BTreeMap::new();
    for (unit_index, unit) in units.iter().enumerate() {
        for item in unit_items(request, unit) {
            if let Some(source_id) = &item.provenance.source_id {
                sources.insert(source_id.clone(), unit_index);
            }
        }
    }
    sources
}

fn item_ids(request: &NormalizedRequest, unit: &Unit) -> Vec<String> {
    unit_items(request, unit)
        .into_iter()
        .map(|item| item.id.clone())
        .collect()
}

fn find_superseded(request: &NormalizedRequest, units: &[Unit]) -> BTreeMap<usize, Exclusion> {
    let mut replacements: BTreeMap<&str, BTreeSet<String>> = BTreeMap::new();
    for item in &request.items {
        for superseded in &item.supersedes {
            replacements
                .entry(superseded.as_str())
                .or_default()
                .insert(item.id.clone());
        }
    }
    let mut superseded: BTreeMap<usize, Exclusion> = BTreeMap::new();
    for (unit_index, unit) in units.iter().enumerate() {
        let items = unit_items(request, unit);
        let is_obsolete = items
            .iter()
            .all(|item| replacements.contains_key(item.id.as_str()));
        if is_obsolete && !unit.mandatory {
            let related_ids: BTreeSet<String> = items
                .iter()
                .flat_map(|item| replacements[item.id.as_str()].iter().cloned())
                .collect();
            superseded.insert(
                unit_index,
                Exclusion {
                    reason: Reason::Superseded,
                    related_ids: related_ids.into_iter().collect(),
                },
            );
        }
    }
    let cited = cited_sources(request, units, &superseded);
    superseded
        .into_iter()
        .filter(|(unit_index, _)| {
            unit_items(request, &units[*unit_index])
                .iter()
                .filter_map(|item| item.provenance.source_id.as_deref())
                .all(|source_id| !cited.contains(source_id))
        })
        .collect()
}

fn cited_sources<'a>(
    request: &'a NormalizedRequest,
    units: &[Unit],
    excluded: &BTreeMap<usize, Exclusion>,
) -> BTreeSet<&'a str> {
    let mut cited = BTreeSet::new();
    for (unit_index, unit) in units.iter().enumerate() {
        if !excluded.contains_key(&unit_index) {
            for item in unit_items(request, unit) {
                cited.extend(item.cites.iter().map(String::as_str));
            }
        }
    }
    cited
}

fn find_duplicates(
    request: &NormalizedRequest,
    units: &[Unit],
    excluded: &BTreeMap<usize, Exclusion>,
) -> BTreeMap<usize, usize> {
    let mut groups: BTreeMap<ContentKey, Vec<usize>> = BTreeMap::new();
    for (unit_index, unit) in units.iter().enumerate() {
        if !excluded.contains_key(&unit_index) {
            groups
                .entry(content_key(request, unit))
                .or_default()
                .push(unit_index);
        }
    }
    let mut representatives = BTreeMap::new();
    for members in groups.into_values() {
        let preferred = members.iter().copied().max_by_key(|unit_index| {
            let unit = &units[*unit_index];
            (
                unit.mandatory,
                unit.supplied_relevance_ppm,
                unit.turn,
                Reverse(*unit_index),
            )
        });
        let Some(representative) = preferred else {
            continue;
        };
        for member in members {
            if member != representative && !units[member].mandatory {
                representatives.insert(member, representative);
            }
        }
    }
    representatives
}

fn content_key(request: &NormalizedRequest, unit: &Unit) -> ContentKey {
    let parts = unit_items(request, unit)
        .into_iter()
        .map(|item| {
            let mut cites = item.cites.clone();
            cites.sort();
            (item.role, canonical_text(&item.text), cites)
        })
        .collect();
    (unit.kind, parts)
}
