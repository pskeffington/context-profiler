use crate::contract::{
    MeasurementStatus, Message, PrefixRecord, PrefixReuse, PrefixSegment, Receipt,
};
use crate::encoding::sha256_hex;

const CHAIN_DOMAIN: &str = "context_profiler.prefix.v1";

pub fn analyze_prefix(
    model_name: &str,
    messages: &[Message],
    framed_tokens: &[u64],
    stable_segments: usize,
    previous: Option<&Receipt>,
) -> PrefixRecord {
    let chain = hash_chain(model_name, messages);
    let segments: Vec<PrefixSegment> = messages
        .iter()
        .zip(chain)
        .zip(framed_tokens)
        .map(|((message, chain_sha256), tokens)| PrefixSegment {
            item_id: message.item_id.clone(),
            chain_sha256,
            tokens: *tokens,
        })
        .collect();
    let stable = &segments[..stable_segments];
    let reuse = previous.and_then(|receipt| measure_reuse(&segments, receipt));
    PrefixRecord {
        stable_segments: stable.len() as u64,
        stable_tokens: stable.iter().map(|segment| segment.tokens).sum(),
        stable_sha256: stable.last().map(|segment| segment.chain_sha256.clone()),
        reuse,
        segments,
    }
}

pub fn hash_chain(model_name: &str, messages: &[Message]) -> Vec<String> {
    let mut link = sha256_hex(format!("{CHAIN_DOMAIN}\n{model_name}").as_bytes());
    let mut chain = Vec::with_capacity(messages.len());
    for message in messages {
        let role = message.role.as_str();
        let content = sha256_hex(message.content.as_bytes());
        link = sha256_hex(format!("{link}\n{role}\n{content}").as_bytes());
        chain.push(link.clone());
    }
    chain
}

fn measure_reuse(current: &[PrefixSegment], previous: &Receipt) -> Option<PrefixReuse> {
    let previous_prefix = previous.prefix.as_ref()?;
    let reusable_segments = current
        .iter()
        .zip(&previous_prefix.segments)
        .take_while(|(left, right)| left.chain_sha256 == right.chain_sha256)
        .count();
    let (reusable, remaining) = current.split_at(reusable_segments);
    Some(PrefixReuse {
        previous_request_id: previous.request_id.clone(),
        reusable_segments: reusable_segments as u64,
        reusable_tokens: reusable.iter().map(|segment| segment.tokens).sum(),
        remaining_tokens: remaining.iter().map(|segment| segment.tokens).sum(),
        cache_hit: MeasurementStatus::NotMeasured,
    })
}
