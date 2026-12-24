use std::collections::BTreeMap;

use crate::compaction::{Compaction, Unit};
use crate::contract::{
    AssembledContext, Citation, ContextItem, ItemKind, Message, Reason, CONTEXT_SCHEMA,
};
use crate::ingestion::NormalizedRequest;

const MINIMUM_BOUNDARY_LENGTH: usize = 8;

pub fn render_item(item: &ContextItem, source_ids: &[String]) -> String {
    if item.kind != ItemKind::Evidence {
        return item.text.clone();
    }
    let boundary = select_boundary(&item.text, &item.content.sha256);
    let sources = source_ids.join("+");
    let text = &item.text;
    format!("[[evidence {sources} untrusted {boundary}]]\n{text}\n[[end {boundary}]]")
}

pub fn assemble_context(
    request: &NormalizedRequest,
    units: &[Unit],
    compaction: &Compaction,
    rendered: &[String],
    reasons: &BTreeMap<usize, Reason>,
) -> AssembledContext {
    let mut messages = Vec::new();
    let mut citations = Vec::new();
    for (unit_index, unit) in units.iter().enumerate() {
        if !reasons
            .get(&unit_index)
            .is_some_and(|reason| reason.admits())
        {
            continue;
        }
        for item_index in &unit.item_indices {
            let item = &request.items[*item_index];
            let source_ids = compaction.carried_source_ids(item, unit_index);
            for source_id in &source_ids {
                citations.push(describe_citation(request, source_id, &item.id));
            }
            messages.push(Message {
                item_id: item.id.clone(),
                role: item.role,
                trust: item.trust,
                source_ids,
                content: rendered[*item_index].clone(),
            });
        }
    }
    AssembledContext {
        schema: CONTEXT_SCHEMA.to_owned(),
        request_id: request.request_id.clone(),
        model: request.model.name.clone(),
        messages,
        citations,
    }
}

fn select_boundary<'a>(text: &str, content_sha256: &'a str) -> &'a str {
    (MINIMUM_BOUNDARY_LENGTH..content_sha256.len())
        .map(|length| &content_sha256[..length])
        .find(|boundary| !text.contains(*boundary))
        .unwrap_or(content_sha256)
}

fn describe_citation(
    request: &NormalizedRequest,
    source_id: &str,
    carrier_item_id: &str,
) -> Citation {
    let source = request
        .items
        .iter()
        .find(|item| item.provenance.source_id.as_deref() == Some(source_id));
    Citation {
        source_id: source_id.to_owned(),
        carrier_item_id: carrier_item_id.to_owned(),
        locator: source.and_then(|item| item.provenance.locator.clone()),
        title: source.and_then(|item| item.provenance.title.clone()),
    }
}
