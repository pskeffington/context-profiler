use std::collections::{BTreeMap, BTreeSet};

use crate::contract::{
    AssembledContext, BudgetAudit, CitationAudit, ContextAudit, ContextItem, ItemKind, Message,
    Outcome, Receipt, Retention, Role, Trust,
};
use crate::error::ProfilerError;
use crate::ingestion::NormalizedRequest;
use crate::measurement::{TokenCounter, TokenMeter};

struct Envelope<'a> {
    source_ids: Vec<&'a str>,
    text: &'a str,
}

struct TracedMessage<'a> {
    message: &'a Message,
    position: usize,
    original: &'a ContextItem,
}

pub fn audit_context(
    request: &NormalizedRequest,
    context: &AssembledContext,
    receipt: &Receipt,
    counter: &dyn TokenCounter,
) -> Result<ContextAudit, ProfilerError> {
    let mut content_changes: Vec<String> = Vec::new();
    let mut traced: Vec<TracedMessage> = Vec::new();
    for message in &context.messages {
        let position = request
            .items
            .iter()
            .position(|item| item.id == message.item_id);
        match position {
            Some(position) => traced.push(TracedMessage {
                message,
                position,
                original: &request.items[position],
            }),
            None => content_changes.push(message.item_id.clone()),
        }
    }
    let altered = traced.iter().filter(|entry| !preserves_content(entry));
    content_changes.extend(altered.map(|entry| entry.original.id.clone()));
    let role_changes = traced
        .iter()
        .filter(|entry| entry.message.role != entry.original.role)
        .map(|entry| entry.original.id.clone())
        .collect();
    Ok(ContextAudit {
        mandatory: audit_mandatory(request, &traced),
        role_changes,
        content_changes,
        order_violations: audit_order(request, &traced),
        trust_violations: audit_trust(&traced),
        citations: audit_citations(request, context, &traced),
        budget: audit_budget(request, context, receipt, counter)?,
    })
}

pub fn list_violations(audit: &ContextAudit, outcome: Outcome) -> Vec<String> {
    let groups = [
        ("mandatory item lost", &audit.mandatory.lost),
        ("role changed", &audit.role_changes),
        ("content changed", &audit.content_changes),
        ("order violated", &audit.order_violations),
        ("trust violated", &audit.trust_violations),
        ("citation unresolved", &audit.citations.unresolved),
        ("source misattributed", &audit.citations.misattributed),
    ];
    let mut violations: Vec<String> = Vec::new();
    for (label, subjects) in groups {
        violations.extend(subjects.iter().map(|subject| format!("{label}: {subject}")));
    }
    if !audit.budget.matches_receipt {
        violations.push("recounted tokens differ from the receipt".to_owned());
    }
    if outcome == Outcome::Assembled && !audit.budget.within_capacity {
        violations.push("charged input exceeds capacity".to_owned());
    }
    violations
}

fn parse_envelope(content: &str) -> Option<Envelope<'_>> {
    let (header, remainder) = content.split_once('\n')?;
    let (text, footer) = remainder.rsplit_once('\n')?;
    let header = header.strip_prefix("[[evidence ")?.strip_suffix("]]")?;
    let boundary = footer.strip_prefix("[[end ")?.strip_suffix("]]")?;
    let (source_ids, declared_boundary) = header.split_once(" untrusted ")?;
    if declared_boundary != boundary || text.contains(boundary) {
        return None;
    }
    Some(Envelope {
        source_ids: source_ids.split('+').collect(),
        text,
    })
}

fn preserves_content(entry: &TracedMessage) -> bool {
    let content = entry.message.content.as_str();
    let expected = entry.original.text.as_str();
    if entry.original.kind == ItemKind::Evidence {
        parse_envelope(content).is_some_and(|envelope| envelope.text == expected)
    } else {
        content == expected
    }
}

fn audit_mandatory(request: &NormalizedRequest, traced: &[TracedMessage]) -> Retention {
    let required: Vec<&ContextItem> = request.items.iter().filter(|item| item.mandatory).collect();
    let lost: Vec<String> = required
        .iter()
        .filter(|item| {
            !traced.iter().any(|entry| {
                entry.original.id == item.id
                    && entry.message.role == item.role
                    && preserves_content(entry)
            })
        })
        .map(|item| item.id.clone())
        .collect();
    Retention {
        required: required.len() as u64,
        retained: (required.len() - lost.len()) as u64,
        lost,
    }
}

fn audit_order(request: &NormalizedRequest, traced: &[TracedMessage]) -> Vec<String> {
    let mut violations = Vec::new();
    let mut previous: Option<(u8, usize)> = None;
    for entry in traced {
        let layer = match entry.original.kind {
            ItemKind::SystemInstruction => 0,
            ItemKind::ToolSchema => 1,
            ItemKind::Conversation if entry.original.turn < request.current_turn => 2,
            ItemKind::Evidence => 3,
            ItemKind::Conversation | ItemKind::CurrentRequest => 4,
        };
        let current = Some((layer, entry.position));
        if current <= previous {
            violations.push(entry.original.id.clone());
        }
        previous = current;
    }
    violations
}

fn audit_trust(traced: &[TracedMessage]) -> Vec<String> {
    let mut violations = Vec::new();
    for entry in traced {
        let is_evidence = entry.original.kind == ItemKind::Evidence;
        let is_untrusted =
            is_evidence || matches!(entry.original.role, Role::Assistant | Role::Tool);
        let has_authority = matches!(entry.message.role, Role::System | Role::Developer);
        let is_mislabelled = is_untrusted && entry.message.trust != Trust::Untrusted;
        let is_unsealed = is_evidence && parse_envelope(&entry.message.content).is_none();
        if is_mislabelled || is_unsealed || (is_untrusted && has_authority) {
            violations.push(entry.original.id.clone());
        }
    }
    violations
}

fn audit_citations(
    request: &NormalizedRequest,
    context: &AssembledContext,
    traced: &[TracedMessage],
) -> CitationAudit {
    let mut sources: BTreeMap<&str, &ContextItem> = BTreeMap::new();
    for item in &request.items {
        if let Some(source_id) = &item.provenance.source_id {
            sources.insert(source_id.as_str(), item);
        }
    }
    let mut carriers: BTreeMap<&str, &str> = BTreeMap::new();
    let mut misattributed: BTreeSet<String> = BTreeSet::new();
    for entry in traced {
        let Some(own_source_id) = &entry.original.provenance.source_id else {
            continue;
        };
        let declared = &entry.message.source_ids;
        let visible = parse_envelope(&entry.message.content)
            .map(|envelope| envelope.source_ids)
            .unwrap_or_default();
        if visible != *declared || !declared.contains(own_source_id) {
            misattributed.insert(own_source_id.clone());
        }
        for source_id in declared {
            let is_same_passage = sources
                .get(source_id.as_str())
                .is_some_and(|source| has_same_words(&source.text, &entry.original.text));
            if !is_same_passage {
                misattributed.insert(source_id.clone());
            }
            carriers.insert(source_id.as_str(), entry.original.id.as_str());
        }
    }
    let mut described: BTreeSet<&str> = BTreeSet::new();
    for citation in &context.citations {
        let source_id = citation.source_id.as_str();
        let is_faithful = sources.get(source_id).is_some_and(|source| {
            source.provenance.locator == citation.locator
                && source.provenance.title == citation.title
        });
        let is_carried = carriers.get(source_id) == Some(&citation.carrier_item_id.as_str());
        if !is_faithful || !is_carried || !described.insert(source_id) {
            misattributed.insert(citation.source_id.clone());
        }
    }
    let mut references = 0;
    let mut unresolved = Vec::new();
    for entry in traced {
        for source_id in &entry.original.cites {
            references += 1;
            if !described.contains(source_id.as_str()) {
                unresolved.push(format!("{} -> {source_id}", entry.original.id));
            }
        }
    }
    CitationAudit {
        references,
        unresolved,
        misattributed: misattributed.into_iter().collect(),
        sources_available: sources.len() as u64,
        sources_retained: described.len() as u64,
    }
}

fn has_same_words(left: &str, right: &str) -> bool {
    left.split_whitespace().eq(right.split_whitespace())
}

fn audit_budget(
    request: &NormalizedRequest,
    context: &AssembledContext,
    receipt: &Receipt,
    counter: &dyn TokenCounter,
) -> Result<BudgetAudit, ProfilerError> {
    let mut meter = TokenMeter::new(counter, &request.model, &request.policy);
    let mut recounted = request.model.framing.tokens_per_request;
    for message in &context.messages {
        recounted += meter.measure(&message.content)?.charged_tokens;
    }
    Ok(BudgetAudit {
        recounted_charged_tokens: recounted,
        matches_receipt: recounted == receipt.budget.charged_input_tokens,
        within_capacity: recounted + request.output_reserve_tokens
            <= request.model.context_window_tokens,
    })
}
