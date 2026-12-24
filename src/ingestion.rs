use std::collections::BTreeSet;
use std::path::Path;

use serde::Serialize;

use crate::contract::{
    ContentInput, ContentReference, ContextItem, ContextRequest, ItemInput, ItemKind, ModelProfile,
    Origin, Policy, Role, Trust, PPM, REQUEST_SCHEMA,
};
use crate::encoding::{json_sha256, read_json, read_text, sha256_hex};
use crate::error::{ItemViolation, ProfilerError, RequestViolation};

pub const MAXIMUM_CONTEXT_WINDOW_TOKENS: u64 = 1_000_000_000;
pub const MAXIMUM_HALF_LIFE_TURNS: u64 = 1_000_000;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NormalizedRequest {
    pub request_id: String,
    pub model: ModelProfile,
    pub output_reserve_tokens: u64,
    pub policy: Policy,
    pub current_turn: u64,
    pub items: Vec<ContextItem>,
    pub sha256: String,
}

impl NormalizedRequest {
    pub fn input_capacity_tokens(&self) -> u64 {
        self.model.context_window_tokens - self.output_reserve_tokens
    }
}

#[derive(Serialize)]
struct RequestFingerprint<'a> {
    request_id: &'a str,
    model: &'a ModelProfile,
    output_reserve_tokens: u64,
    policy: &'a Policy,
    items: &'a [ContextItem],
}

pub fn load_request(path: &Path) -> Result<NormalizedRequest, ProfilerError> {
    let request: ContextRequest = read_json(path)?;
    normalize_request(request, base_directory(path))
}

pub fn base_directory(path: &Path) -> &Path {
    path.parent().unwrap_or(Path::new("."))
}

pub fn normalize_request(
    request: ContextRequest,
    base_directory: &Path,
) -> Result<NormalizedRequest, ProfilerError> {
    validate_envelope(&request)?;
    let items = request
        .items
        .into_iter()
        .map(|item| classify_item(item, base_directory))
        .collect::<Result<Vec<ContextItem>, ProfilerError>>()?;
    let current_turn = resolve_current_turn(&items)?;
    validate_order(&items, current_turn)?;
    validate_references(&items)?;
    let sha256 = json_sha256(
        "request fingerprint",
        &RequestFingerprint {
            request_id: &request.request_id,
            model: &request.model,
            output_reserve_tokens: request.output_reserve_tokens,
            policy: &request.policy,
            items: &items,
        },
    )?;
    Ok(NormalizedRequest {
        request_id: request.request_id,
        model: request.model,
        output_reserve_tokens: request.output_reserve_tokens,
        policy: request.policy,
        current_turn,
        items,
        sha256,
    })
}

fn validate_envelope(request: &ContextRequest) -> Result<(), RequestViolation> {
    let window = request.model.context_window_tokens;
    let framing = request.model.framing;
    let policy = request.policy;
    if request.schema != REQUEST_SCHEMA {
        return Err(RequestViolation::UnsupportedSchema(request.schema.clone()));
    }
    if request.request_id.trim().is_empty() {
        return Err(RequestViolation::EmptyRequestId);
    }
    if request.model.name.trim().is_empty() {
        return Err(RequestViolation::EmptyModelName);
    }
    if window > MAXIMUM_CONTEXT_WINDOW_TOKENS {
        return Err(RequestViolation::ContextWindowTooLarge);
    }
    if request.output_reserve_tokens == 0 {
        return Err(RequestViolation::MissingOutputReserve);
    }
    let reserved = request
        .output_reserve_tokens
        .saturating_add(framing.tokens_per_request)
        .saturating_add(framing.tokens_per_message);
    if reserved >= window {
        return Err(RequestViolation::NoInputCapacity);
    }
    if policy.minimum_utility_ppm > PPM {
        return Err(RequestViolation::PolicyOutOfRange("minimum_utility_ppm"));
    }
    if policy.approximation_margin_ppm > PPM {
        return Err(RequestViolation::PolicyOutOfRange(
            "approximation_margin_ppm",
        ));
    }
    if !(1..=MAXIMUM_HALF_LIFE_TURNS).contains(&policy.recency_half_life_turns) {
        return Err(RequestViolation::PolicyOutOfRange(
            "recency_half_life_turns",
        ));
    }
    Ok(())
}

fn classify_item(input: ItemInput, base_directory: &Path) -> Result<ContextItem, ProfilerError> {
    if let Some(violation) = find_violation(&input) {
        return Err(ProfilerError::InvalidItem {
            item_id: input.id,
            violation,
        });
    }
    let text = resolve_content(&input.id, input.content, base_directory)?;
    if text.trim().is_empty() {
        return Err(ProfilerError::InvalidItem {
            item_id: input.id,
            violation: ItemViolation::EmptyContent,
        });
    }
    let content = ContentReference {
        sha256: sha256_hex(text.as_bytes()),
        bytes: text.len() as u64,
    };
    Ok(ContextItem {
        id: input.id,
        kind: input.kind,
        role: input.role,
        trust: classify_trust(input.kind, input.provenance.origin),
        provenance: input.provenance,
        turn: input.turn,
        mandatory: input.mandatory.unwrap_or(is_always_required(input.kind)),
        relevance_ppm: input.relevance_ppm,
        supersedes: input.supersedes,
        cites: input.cites,
        content,
        text,
    })
}

fn resolve_content(
    item_id: &str,
    content: ContentInput,
    base_directory: &Path,
) -> Result<String, ProfilerError> {
    match content {
        ContentInput::Inline { text } => Ok(text),
        ContentInput::File { path, sha256 } => {
            let text = read_text(&base_directory.join(path))?;
            let actual = sha256_hex(text.as_bytes());
            if actual == sha256 {
                Ok(text)
            } else {
                Err(ProfilerError::InvalidItem {
                    item_id: item_id.to_owned(),
                    violation: ItemViolation::ContentHashMismatch {
                        expected: sha256,
                        actual,
                    },
                })
            }
        }
    }
}

fn find_violation(input: &ItemInput) -> Option<ItemViolation> {
    let kind = input.kind;
    let role = input.role;
    let origin = input.provenance.origin;
    let cites_allowed = !matches!(kind, ItemKind::Evidence | ItemKind::ToolSchema);
    if input.id.trim().is_empty() {
        return Some(ItemViolation::EmptyId);
    }
    if !is_role_allowed(kind, role) {
        return Some(ItemViolation::RoleNotAllowed { kind, role });
    }
    if !is_origin_allowed(kind, role, origin) {
        return Some(ItemViolation::OriginNotAllowed { kind, role, origin });
    }
    if is_always_required(kind) && input.mandatory == Some(false) {
        return Some(ItemViolation::OptionalRequiredItem);
    }
    if let Some(relevance_ppm) = input.relevance_ppm {
        if relevance_ppm > PPM {
            return Some(ItemViolation::RelevanceOutOfRange(relevance_ppm));
        }
    }
    if !cites_allowed && !input.cites.is_empty() {
        return Some(ItemViolation::UnexpectedCitation);
    }
    match (kind == ItemKind::Evidence, &input.provenance.source_id) {
        (true, Some(source_id)) if is_valid_source_id(source_id) => None,
        (true, _) => Some(ItemViolation::InvalidSourceId),
        (false, Some(_)) => Some(ItemViolation::UnexpectedSourceId),
        (false, None) => None,
    }
}

fn is_role_allowed(kind: ItemKind, role: Role) -> bool {
    match kind {
        ItemKind::SystemInstruction | ItemKind::ToolSchema => {
            matches!(role, Role::System | Role::Developer)
        }
        ItemKind::Conversation => matches!(role, Role::User | Role::Assistant | Role::Tool),
        ItemKind::Evidence => matches!(role, Role::User | Role::Tool),
        ItemKind::CurrentRequest => role == Role::User,
    }
}

fn is_origin_allowed(kind: ItemKind, role: Role, origin: Origin) -> bool {
    match kind {
        ItemKind::SystemInstruction | ItemKind::ToolSchema => origin == Origin::Operator,
        ItemKind::Conversation => matches!(
            (role, origin),
            (Role::User, Origin::User)
                | (Role::Assistant, Origin::Model)
                | (Role::Tool, Origin::Tool)
        ),
        ItemKind::Evidence => matches!(origin, Origin::Retrieval | Origin::Tool | Origin::User),
        ItemKind::CurrentRequest => origin == Origin::User,
    }
}

fn is_always_required(kind: ItemKind) -> bool {
    matches!(kind, ItemKind::SystemInstruction | ItemKind::CurrentRequest)
}

fn is_valid_source_id(source_id: &str) -> bool {
    !source_id.is_empty()
        && source_id
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || b"._:-".contains(&byte))
}

fn classify_trust(kind: ItemKind, origin: Origin) -> Trust {
    match (kind, origin) {
        (ItemKind::Evidence, _) => Trust::Untrusted,
        (_, Origin::Operator | Origin::User) => Trust::Trusted,
        (_, Origin::Model | Origin::Tool | Origin::Retrieval) => Trust::Untrusted,
    }
}

fn resolve_current_turn(items: &[ContextItem]) -> Result<u64, RequestViolation> {
    let turns: BTreeSet<u64> = items
        .iter()
        .filter(|item| item.kind == ItemKind::CurrentRequest)
        .map(|item| item.turn)
        .collect();
    if turns.len() > 1 {
        return Err(RequestViolation::MultipleCurrentTurns);
    }
    turns
        .first()
        .copied()
        .ok_or(RequestViolation::MissingCurrentRequest)
}

fn validate_order(items: &[ContextItem], current_turn: u64) -> Result<(), ProfilerError> {
    let mut latest_turn = 0;
    for item in items {
        if item.turn > current_turn {
            return Err(invalid_item(item, ItemViolation::FutureTurn));
        }
        if matches!(item.kind, ItemKind::Conversation | ItemKind::CurrentRequest) {
            if item.turn < latest_turn {
                return Err(invalid_item(item, ItemViolation::TurnOutOfOrder));
            }
            latest_turn = item.turn;
        }
    }
    Ok(())
}

fn validate_references(items: &[ContextItem]) -> Result<(), ProfilerError> {
    let mut item_ids: BTreeSet<&str> = BTreeSet::new();
    let mut source_ids: BTreeSet<&str> = BTreeSet::new();
    for item in items {
        for superseded in &item.supersedes {
            if !item_ids.contains(superseded.as_str()) {
                let violation = ItemViolation::InvalidSupersession(superseded.clone());
                return Err(invalid_item(item, violation));
            }
        }
        if !item_ids.insert(item.id.as_str()) {
            return Err(invalid_item(item, ItemViolation::DuplicateId));
        }
        if let Some(source_id) = &item.provenance.source_id {
            if !source_ids.insert(source_id.as_str()) {
                let violation = ItemViolation::DuplicateSourceId(source_id.clone());
                return Err(invalid_item(item, violation));
            }
        }
    }
    for item in items {
        for source_id in &item.cites {
            if !source_ids.contains(source_id.as_str()) {
                let violation = ItemViolation::UnknownCitation(source_id.clone());
                return Err(invalid_item(item, violation));
            }
        }
    }
    Ok(())
}

fn invalid_item(item: &ContextItem, violation: ItemViolation) -> ProfilerError {
    ProfilerError::InvalidItem {
        item_id: item.id.clone(),
        violation,
    }
}
