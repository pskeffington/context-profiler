use std::fs;
use std::path::Path;

use serde::de::DeserializeOwned;
use serde::Serialize;
use sha2::{Digest, Sha256};

use crate::error::ProfilerError;

pub fn sha256_hex(bytes: &[u8]) -> String {
    Sha256::digest(bytes)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

pub fn read_text(path: &Path) -> Result<String, ProfilerError> {
    fs::read_to_string(path).map_err(|source| ProfilerError::FileAccess {
        path: path.display().to_string(),
        source,
    })
}

pub fn write_text(path: &Path, text: &str) -> Result<(), ProfilerError> {
    fs::write(path, text).map_err(|source| ProfilerError::FileAccess {
        path: path.display().to_string(),
        source,
    })
}

pub fn parse_json<T: DeserializeOwned>(path: &Path, text: &str) -> Result<T, ProfilerError> {
    serde_json::from_str(text).map_err(|source| ProfilerError::InvalidJson {
        path: path.display().to_string(),
        source,
    })
}

pub fn read_json<T: DeserializeOwned>(path: &Path) -> Result<T, ProfilerError> {
    parse_json(path, &read_text(path)?)
}

pub fn compact_json<T: Serialize>(
    subject: &'static str,
    value: &T,
) -> Result<String, ProfilerError> {
    serde_json::to_string(value).map_err(|source| ProfilerError::Serialization { subject, source })
}

pub fn pretty_json<T: Serialize>(
    subject: &'static str,
    value: &T,
) -> Result<String, ProfilerError> {
    let text = serde_json::to_string_pretty(value)
        .map_err(|source| ProfilerError::Serialization { subject, source })?;
    Ok(text + "\n")
}

pub fn json_sha256<T: Serialize>(
    subject: &'static str,
    value: &T,
) -> Result<String, ProfilerError> {
    let text = compact_json(subject, value)?;
    Ok(sha256_hex(text.as_bytes()))
}
