use std::collections::BTreeMap;
use std::num::NonZeroU64;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use ureq::Agent;

use crate::contract::{CounterIdentity, Exactness, ModelProfile, Policy, TokenCount, PPM};
use crate::encoding::sha256_hex;
use crate::error::ProfilerError;

const SERVER_TIMEOUT_SECONDS: u64 = 30;

pub trait TokenCounter {
    fn identity(&self) -> &CounterIdentity;
    fn count(&self, text: &str) -> Result<u64, ProfilerError>;
}

pub struct HeuristicCounter {
    identity: CounterIdentity,
    bytes_per_token: NonZeroU64,
}

impl HeuristicCounter {
    pub fn new(bytes_per_token: NonZeroU64) -> Self {
        Self {
            identity: CounterIdentity {
                name: "utf8_bytes_heuristic".to_owned(),
                model: None,
                exactness: Exactness::Approximate,
                parameters: format!("bytes_per_token={bytes_per_token}"),
            },
            bytes_per_token,
        }
    }
}

impl TokenCounter for HeuristicCounter {
    fn identity(&self) -> &CounterIdentity {
        &self.identity
    }

    fn count(&self, text: &str) -> Result<u64, ProfilerError> {
        Ok((text.len() as u64).div_ceil(self.bytes_per_token.get()))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ServerProtocol {
    LlamaCpp,
    Vllm,
}

pub struct ServerCounter {
    identity: CounterIdentity,
    protocol: ServerProtocol,
    model: String,
    endpoint: String,
    agent: Agent,
}

#[derive(Deserialize)]
struct ServedModels {
    data: Vec<ServedModel>,
}

#[derive(Deserialize)]
struct ServedModel {
    id: String,
}

#[derive(Serialize)]
#[serde(untagged)]
enum TokenizeRequest<'a> {
    LlamaCpp {
        content: &'a str,
        add_special: bool,
        parse_special: bool,
    },
    Vllm {
        model: &'a str,
        prompt: &'a str,
        add_special_tokens: bool,
    },
}

#[derive(Deserialize)]
struct TokenizeResponse {
    tokens: Vec<i64>,
}

impl ServerCounter {
    pub fn connect(
        protocol: ServerProtocol,
        base_url: &str,
        model: &str,
    ) -> Result<Self, ProfilerError> {
        let agent: Agent = Agent::config_builder()
            .timeout_global(Some(Duration::from_secs(SERVER_TIMEOUT_SECONDS)))
            .proxy(None)
            .build()
            .into();
        let base_url = base_url.trim_end_matches('/');
        let models_endpoint = format!("{base_url}/v1/models");
        let served = fetch_served_models(&agent, &models_endpoint)
            .map_err(|error| unavailable(&models_endpoint, &error))?;
        let served_ids: Vec<String> = served.data.into_iter().map(|entry| entry.id).collect();
        if !served_ids.iter().any(|served_id| served_id == model) {
            return Err(ProfilerError::ModelNotServed {
                requested: model.to_owned(),
                endpoint: models_endpoint,
                served: served_ids.join(", "),
            });
        }
        let name = match protocol {
            ServerProtocol::LlamaCpp => "llama_cpp_tokenize",
            ServerProtocol::Vllm => "vllm_tokenize",
        };
        Ok(Self {
            identity: CounterIdentity {
                name: name.to_owned(),
                model: Some(model.to_owned()),
                exactness: Exactness::Approximate,
                parameters: "special_tokens_added=false;scope=isolated_segment".to_owned(),
            },
            protocol,
            model: model.to_owned(),
            endpoint: format!("{base_url}/tokenize"),
            agent,
        })
    }

    fn tokenize(&self, text: &str) -> Result<TokenizeResponse, ureq::Error> {
        let payload = match self.protocol {
            ServerProtocol::LlamaCpp => TokenizeRequest::LlamaCpp {
                content: text,
                add_special: false,
                parse_special: true,
            },
            ServerProtocol::Vllm => TokenizeRequest::Vllm {
                model: &self.model,
                prompt: text,
                add_special_tokens: false,
            },
        };
        let mut response = self
            .agent
            .post(self.endpoint.as_str())
            .send_json(&payload)?;
        response.body_mut().read_json::<TokenizeResponse>()
    }
}

impl TokenCounter for ServerCounter {
    fn identity(&self) -> &CounterIdentity {
        &self.identity
    }

    fn count(&self, text: &str) -> Result<u64, ProfilerError> {
        let response = self
            .tokenize(text)
            .map_err(|error| unavailable(&self.endpoint, &error))?;
        Ok(response.tokens.len() as u64)
    }
}

fn fetch_served_models(agent: &Agent, endpoint: &str) -> Result<ServedModels, ureq::Error> {
    let mut response = agent.get(endpoint).call()?;
    response.body_mut().read_json::<ServedModels>()
}

fn unavailable(endpoint: &str, error: &ureq::Error) -> ProfilerError {
    ProfilerError::CounterUnavailable {
        endpoint: endpoint.to_owned(),
        detail: error.to_string(),
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Measurement {
    pub tokens: TokenCount,
    pub framed_tokens: u64,
    pub charged_tokens: u64,
}

pub struct TokenMeter<'a> {
    counter: &'a dyn TokenCounter,
    exactness: Exactness,
    margin_ppm: u64,
    tokens_per_message: u64,
    counts: BTreeMap<String, u64>,
}

impl<'a> TokenMeter<'a> {
    pub fn new(counter: &'a dyn TokenCounter, model: &ModelProfile, policy: &Policy) -> Self {
        let exactness = resolve_exactness(counter.identity(), &model.name);
        let margin_ppm = match exactness {
            Exactness::Exact => 0,
            Exactness::Approximate => policy.approximation_margin_ppm,
        };
        Self {
            counter,
            exactness,
            margin_ppm,
            tokens_per_message: model.framing.tokens_per_message,
            counts: BTreeMap::new(),
        }
    }

    pub fn exactness(&self) -> Exactness {
        self.exactness
    }

    pub fn margin_ppm(&self) -> u64 {
        self.margin_ppm
    }

    pub fn measure(&mut self, text: &str) -> Result<Measurement, ProfilerError> {
        let key = sha256_hex(text.as_bytes());
        let cached = self.counts.get(&key).copied();
        let count = match cached {
            Some(count) => count,
            None => {
                let count = self.counter.count(text)?;
                self.counts.insert(key, count);
                count
            }
        };
        let padded = (count * (PPM + self.margin_ppm)).div_ceil(PPM);
        Ok(Measurement {
            tokens: TokenCount {
                count,
                exactness: self.exactness,
            },
            framed_tokens: count + self.tokens_per_message,
            charged_tokens: (padded + self.tokens_per_message).max(1),
        })
    }
}

pub fn resolve_exactness(identity: &CounterIdentity, model_name: &str) -> Exactness {
    if identity.model.as_deref() == Some(model_name) {
        identity.exactness
    } else {
        Exactness::Approximate
    }
}
