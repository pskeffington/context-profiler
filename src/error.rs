use crate::contract::{ItemKind, Origin, Role};

#[derive(Debug, thiserror::Error)]
pub enum ProfilerError {
    #[error("cannot access {path}: {source}")]
    FileAccess {
        path: String,
        source: std::io::Error,
    },
    #[error("invalid JSON in {path}: {source}")]
    InvalidJson {
        path: String,
        source: serde_json::Error,
    },
    #[error("cannot serialize {subject}: {source}")]
    Serialization {
        subject: &'static str,
        source: serde_json::Error,
    },
    #[error("invalid request: {0}")]
    InvalidRequest(#[from] RequestViolation),
    #[error("invalid item `{item_id}`: {violation}")]
    InvalidItem {
        item_id: String,
        violation: ItemViolation,
    },
    #[error("invalid task `{task_id}`: {detail}")]
    InvalidTask { task_id: String, detail: String },
    #[error("counter option `{0}` is required")]
    MissingCounterOption(&'static str),
    #[error("token counter at {endpoint} failed: {detail}")]
    CounterUnavailable { endpoint: String, detail: String },
    #[error("model `{requested}` is not served at {endpoint}; served models: {served}")]
    ModelNotServed {
        requested: String,
        endpoint: String,
        served: String,
    },
    #[error("assembled context failed its audit: {0}")]
    AuditFailed(String),
    #[error("database error: {0}")]
    Database(#[from] rusqlite::Error),
    #[error("migration {0} does not match its recorded checksum")]
    MigrationChanged(i64),
    #[error("database schema version {0} is newer than this program supports")]
    UnsupportedDatabase(i64),
    #[error("value {0} exceeds the database integer range")]
    IntegerRange(u64),
}

#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum RequestViolation {
    #[error("unsupported schema `{0}`")]
    UnsupportedSchema(String),
    #[error("request_id is empty")]
    EmptyRequestId,
    #[error("model name is empty")]
    EmptyModelName,
    #[error("context_window_tokens exceeds the supported maximum")]
    ContextWindowTooLarge,
    #[error("output_reserve_tokens must be positive")]
    MissingOutputReserve,
    #[error("output reserve and framing leave no input capacity")]
    NoInputCapacity,
    #[error("policy value `{0}` is out of range")]
    PolicyOutOfRange(&'static str),
    #[error("no current_request item is present")]
    MissingCurrentRequest,
    #[error("current_request items span several turns")]
    MultipleCurrentTurns,
}

#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum ItemViolation {
    #[error("id is empty")]
    EmptyId,
    #[error("id is duplicated")]
    DuplicateId,
    #[error("content is empty")]
    EmptyContent,
    #[error("content hash is {actual}, expected {expected}")]
    ContentHashMismatch { expected: String, actual: String },
    #[error("role {role:?} is not allowed for {kind:?}")]
    RoleNotAllowed { kind: ItemKind, role: Role },
    #[error("origin {origin:?} is not allowed for {kind:?} with role {role:?}")]
    OriginNotAllowed {
        kind: ItemKind,
        role: Role,
        origin: Origin,
    },
    #[error("instructions and current requests cannot be optional")]
    OptionalRequiredItem,
    #[error("relevance_ppm {0} exceeds 1000000")]
    RelevanceOutOfRange(u64),
    #[error("evidence requires a source_id of ASCII letters, digits, `.`, `_`, `:`, or `-`")]
    InvalidSourceId,
    #[error("source_id is only valid on evidence")]
    UnexpectedSourceId,
    #[error("source_id `{0}` is duplicated")]
    DuplicateSourceId(String),
    #[error("evidence and tool schemas cannot cite sources")]
    UnexpectedCitation,
    #[error("cited source `{0}` is not supplied")]
    UnknownCitation(String),
    #[error("superseded item `{0}` does not precede this item")]
    InvalidSupersession(String),
    #[error("turn precedes an earlier dialogue item")]
    TurnOutOfOrder,
    #[error("turn is later than the current request")]
    FutureTurn,
}
