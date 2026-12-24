use context_profiler::audit::{audit_context, list_violations};
use context_profiler::contract::{ContextRequest, Outcome, Strategy};
use context_profiler::ingestion::normalize_request;
use context_profiler::measurement::HeuristicCounter;
use context_profiler::pipeline::run_strategy;
use serde_json::{json, Value};
use std::num::NonZeroU64;
use std::path::Path;

struct Lcg(u64);

impl Lcg {
    fn next_u64(&mut self) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        self.0 >> 33
    }

    fn below(&mut self, bound: u64) -> u64 {
        self.next_u64() % bound
    }

    fn chance(&mut self, numerator: u64, denominator: u64) -> bool {
        self.below(denominator) < numerator
    }
}

const WORDS: [&str; 12] = [
    "cache", "latency", "metric", "shard", "replica", "budget", "token", "index", "driver",
    "notes", "passage", "policy",
];

fn text(rng: &mut Lcg, low: u64, high: u64) -> String {
    let count = low + rng.below(high - low + 1);
    let words: Vec<&str> = (0..count)
        .map(|_| WORDS[rng.below(WORDS.len() as u64) as usize])
        .collect();
    format!("{}.", words.join(" "))
}

fn item(
    identifier: &str,
    kind: &str,
    role: &str,
    origin: &str,
    turn: u64,
    body: &str,
    extra: Value,
) -> Value {
    let mut record = json!({
        "id": identifier,
        "kind": kind,
        "role": role,
        "provenance": { "origin": origin },
        "turn": turn,
        "content": { "type": "inline", "text": body },
    });
    if let Some(source) = extra.get("source_id").and_then(Value::as_str) {
        record["provenance"]["source_id"] = json!(source);
    }
    if let Some(relevance) = extra.get("relevance_ppm") {
        record["relevance_ppm"] = relevance.clone();
    }
    if let Some(cites) = extra.get("cites") {
        record["cites"] = cites.clone();
    }
    record
}

fn random_request(rng: &mut Lcg, index: u64) -> Value {
    let window = 160 + rng.below(540);
    let reserve = 1 + rng.below(window / 4);
    let current_turn = 2 + rng.below(5);
    let mut evidence_sources: Vec<String> = Vec::new();
    let mut evidence_bodies: Vec<String> = Vec::new();
    let mut ordered: Vec<Value> = Vec::new();
    for k in 0..rng.below(6) {
        let body = if !evidence_bodies.is_empty() && rng.chance(1, 4) {
            let pick = rng.below(evidence_bodies.len() as u64) as usize;
            evidence_bodies[pick].clone()
        } else {
            text(rng, 3, 25)
        };
        evidence_bodies.push(body.clone());
        let source = format!("doc-{k}");
        let (role, origin) = if rng.chance(1, 2) {
            ("tool", "retrieval")
        } else {
            ("user", "retrieval")
        };
        let turn = rng.below(current_turn + 1);
        let mut extra = json!({ "source_id": source });
        if rng.chance(1, 2) {
            extra["relevance_ppm"] = json!(rng.below(1_000_001));
        }
        let position = rng.below(ordered.len() as u64 + 1) as usize;
        ordered.insert(
            position,
            item(
                &format!("ev-{k}"),
                "evidence",
                role,
                origin,
                turn,
                &body,
                extra,
            ),
        );
        evidence_sources.push(source);
    }
    let mut conversation_turns: Vec<u64> = (0..rng.below(5))
        .map(|_| 1 + rng.below(current_turn))
        .collect();
    conversation_turns.sort();
    let mut conversation: Vec<Value> = Vec::new();
    for (k, turn) in conversation_turns.into_iter().enumerate() {
        let (role, origin) = match rng.below(3) {
            0 => ("user", "user"),
            1 => ("assistant", "model"),
            _ => ("tool", "tool"),
        };
        conversation.push(item(
            &format!("conv-{k}"),
            "conversation",
            role,
            origin,
            turn,
            &text(rng, 3, 20),
            json!({}),
        ));
    }
    let mut merged = conversation;
    for entry in ordered {
        let position = rng.below(merged.len() as u64 + 1) as usize;
        merged.insert(position, entry);
    }
    let mut items = vec![item(
        "sys",
        "system_instruction",
        "system",
        "operator",
        0,
        &text(rng, 4, 25),
        json!({}),
    )];
    if !evidence_sources.is_empty() && rng.chance(1, 2) {
        let cited = evidence_sources[0].clone();
        items[0]["cites"] = json!([cited]);
    }
    if rng.chance(3, 5) {
        items.push(item(
            "tool-0",
            "tool_schema",
            "developer",
            "operator",
            0,
            &text(rng, 4, 15),
            json!({}),
        ));
    }
    items.extend(merged);
    items.push(item(
        "current",
        "current_request",
        "user",
        "user",
        current_turn,
        &text(rng, 3, 12),
        json!({}),
    ));
    let framing = json!({
        "tokens_per_message": rng.below(7),
        "tokens_per_request": rng.below(9),
        "basis": "assumed",
    });
    let ranking = if rng.chance(1, 2) {
        "density"
    } else {
        "relevance"
    };
    let minimum = [0u64, 100_000, 400_000][rng.below(3) as usize];
    let margin = [0u64, 150_000][rng.below(2) as usize];
    json!({
        "schema": "context_profiler.request.v1",
        "request_id": format!("random-{index}"),
        "model": { "name": "random-model", "context_window_tokens": window, "framing": framing },
        "output_reserve_tokens": reserve,
        "policy": {
            "ranking": ranking,
            "minimum_utility_ppm": minimum,
            "recency_half_life_turns": 1 + rng.below(8),
            "approximation_margin_ppm": margin,
        },
        "items": items,
    })
}

fn violations_for(value: Value) -> Vec<String> {
    let request: ContextRequest =
        serde_json::from_value(value).expect("generator emits well-formed requests");
    let normalized =
        normalize_request(request, Path::new(".")).expect("generator emits valid requests");
    let counter = HeuristicCounter::new(NonZeroU64::new(4).expect("nonzero"));
    let profile =
        run_strategy(Strategy::Profiled, &normalized, &counter, None).expect("strategy runs");
    let receipt = serde_json::to_value(&profile.receipt).expect("receipt serializes");
    let repeat =
        run_strategy(Strategy::Profiled, &normalized, &counter, None).expect("strategy runs");
    let mut failures: Vec<String> = Vec::new();
    if serde_json::to_value(&repeat.receipt).expect("serializes") != receipt {
        failures.push("nondeterministic receipt".to_owned());
    }
    let capacity = receipt["budget"]["input_capacity_tokens"]
        .as_u64()
        .expect("capacity");
    let charged = receipt["budget"]["charged_input_tokens"]
        .as_u64()
        .expect("charged");
    let mandatory = receipt["budget"]["mandatory_charged_tokens"]
        .as_u64()
        .expect("mandatory");
    let request_framing = receipt["budget"]["framing"]["tokens_per_request"]
        .as_u64()
        .expect("framing");
    match profile.receipt.outcome {
        Outcome::Blocked => {
            if mandatory + request_framing <= capacity {
                failures.push("blocked without mandatory overflow".to_owned());
            }
        }
        _ => {
            if charged > capacity {
                failures.push("charged input exceeds capacity".to_owned());
            }
            for entry in receipt["items"].as_array().expect("items") {
                if entry["mandatory"] == json!(true) && entry["decision"] != json!("retained") {
                    failures.push(format!("mandatory item not retained: {}", entry["id"]));
                }
            }
            if let Some(context) = &profile.context {
                let audit = audit_context(&normalized, context, &profile.receipt, &counter)
                    .expect("audit runs");
                for violation in list_violations(&audit, profile.receipt.outcome) {
                    failures.push(format!("audit: {violation}"));
                }
            }
        }
    }
    if let Some(selection) = receipt["selection"].as_object() {
        if selection["maximum_gap_ppm"].as_u64().expect("gap") > 1_000_000 {
            failures.push("gap above one million ppm".to_owned());
        }
    }
    failures
}

#[test]
fn random_requests_satisfy_profiler_invariants() {
    let mut rng = Lcg(20261224);
    let mut failures: Vec<String> = Vec::new();
    for index in 0..150 {
        let value = random_request(&mut rng, index);
        for failure in violations_for(value) {
            failures.push(format!("case {index}: {failure}"));
        }
    }
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}
