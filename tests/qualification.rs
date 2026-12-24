use context_profiler::contract::{Outcome, Receipt, Strategy};
use context_profiler::error::ProfilerError;
use context_profiler::ingestion::load_request;
use context_profiler::measurement::HeuristicCounter;
use context_profiler::pipeline::run_strategy;
use serde_json::{json, Value};
use std::fs;
use std::num::NonZeroU64;
use std::path::PathBuf;

fn fixture(relative: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("fixtures")
        .join(relative)
}

fn read_value(relative: &str) -> Value {
    let text = fs::read_to_string(fixture(relative)).expect("fixture is readable");
    serde_json::from_str(&text).expect("fixture is valid JSON")
}

fn heuristic() -> HeuristicCounter {
    HeuristicCounter::new(NonZeroU64::new(4).expect("four bytes per token"))
}

fn variant_name(debug: &str) -> String {
    debug
        .chars()
        .take_while(|character| character.is_alphanumeric())
        .collect()
}

fn rejection_of(error: &ProfilerError) -> (String, String, Option<String>) {
    match error {
        ProfilerError::InvalidRequest(violation) => (
            "request".to_owned(),
            variant_name(&format!("{violation:?}")),
            None,
        ),
        ProfilerError::InvalidItem { item_id, violation } => (
            "item".to_owned(),
            variant_name(&format!("{violation:?}")),
            Some(item_id.clone()),
        ),
        other => (
            "other".to_owned(),
            variant_name(&format!("{other:?}")),
            None,
        ),
    }
}

fn project_receipt(receipt: &Value) -> Value {
    let items: Vec<Value> = receipt["items"]
        .as_array()
        .expect("items is an array")
        .iter()
        .map(|item| {
            json!({
                "id": item["id"],
                "decision": item["decision"],
                "reason": item["reason"],
                "tokens": item["tokens"]["count"],
                "charged_tokens": item["charged_tokens"],
                "utility_ppm": item["utility_ppm"],
                "recency_ppm": item["recency_ppm"],
                "related_ids": item["related_ids"],
            })
        })
        .collect();
    let prefix = if receipt["prefix"].is_null() {
        Value::Null
    } else {
        let reuse = if receipt["prefix"]["reuse"].is_null() {
            Value::Null
        } else {
            json!({
                "reusable_segments": receipt["prefix"]["reuse"]["reusable_segments"],
                "reusable_tokens": receipt["prefix"]["reuse"]["reusable_tokens"],
                "remaining_tokens": receipt["prefix"]["reuse"]["remaining_tokens"],
                "cache_hit": receipt["prefix"]["reuse"]["cache_hit"],
            })
        };
        json!({
            "stable_segments": receipt["prefix"]["stable_segments"],
            "stable_tokens": receipt["prefix"]["stable_tokens"],
            "stable_sha256": receipt["prefix"]["stable_sha256"],
            "reuse": reuse,
        })
    };
    json!({
        "outcome": receipt["outcome"],
        "budget": {
            "input_capacity_tokens": receipt["budget"]["input_capacity_tokens"],
            "charged_input_tokens": receipt["budget"]["charged_input_tokens"],
            "mandatory_charged_tokens": receipt["budget"]["mandatory_charged_tokens"],
            "optional_charged_tokens": receipt["budget"]["optional_charged_tokens"],
            "input_tokens": receipt["budget"]["input_tokens"]["count"],
        },
        "items": items,
        "selection": receipt["selection"],
        "prefix": prefix,
    })
}

fn project_messages(context: &Value) -> Value {
    let messages: Vec<Value> = context["messages"]
        .as_array()
        .expect("messages is an array")
        .iter()
        .map(|message| {
            json!({
                "item_id": message["item_id"],
                "role": message["role"],
                "trust": message["trust"],
                "source_ids": message.get("source_ids").cloned().unwrap_or_else(|| json!([])),
                "content": message["content"],
            })
        })
        .collect();
    Value::Array(messages)
}

fn project_citations(context: &Value) -> Value {
    let citations: Vec<Value> = context["citations"]
        .as_array()
        .expect("citations is an array")
        .iter()
        .map(|citation| {
            json!({
                "source_id": citation["source_id"],
                "carrier_item_id": citation["carrier_item_id"],
            })
        })
        .collect();
    Value::Array(citations)
}

struct Observed {
    receipt: Receipt,
    projection: Value,
    messages: Value,
    citations: Value,
}

fn observe(path: &str, strategy: Strategy, previous: Option<&Receipt>) -> Observed {
    let request = load_request(&fixture(path)).expect("fixture normalizes");
    let profile = run_strategy(strategy, &request, &heuristic(), previous).expect("strategy runs");
    let receipt_value = serde_json::to_value(&profile.receipt).expect("receipt serializes");
    let (messages, citations) = match &profile.context {
        Some(context) => {
            let value = serde_json::to_value(context).expect("context serializes");
            (project_messages(&value), project_citations(&value))
        }
        None => (json!([]), json!([])),
    };
    Observed {
        projection: project_receipt(&receipt_value),
        receipt: profile.receipt,
        messages,
        citations,
    }
}

fn previous_receipt(name: &str, strategy: Strategy) -> Option<Receipt> {
    if name != "prefix_reuse" {
        return None;
    }
    Some(observe("requests/prefix_reuse_previous.json", strategy, None).receipt)
}

#[test]
fn valid_fixtures_match_the_independent_oracle() {
    let manifest = read_value("manifest.json");
    let mut failures: Vec<String> = Vec::new();
    for entry in manifest["valid"].as_array().expect("valid list") {
        let name = entry.as_str().expect("fixture name is text");
        let expected = read_value(&format!("expected/{name}.json"));
        if expected["result"] != json!("normalized") {
            failures.push(format!("{name}: expectation is not a normalized record"));
            continue;
        }
        let previous_full = previous_receipt(name, Strategy::FullContext);
        let previous_profiled = previous_receipt(name, Strategy::Profiled);
        let path = format!("requests/{name}.json");
        let full = observe(&path, Strategy::FullContext, previous_full.as_ref());
        let profiled = observe(&path, Strategy::Profiled, previous_profiled.as_ref());
        let repeat = observe(&path, Strategy::Profiled, previous_profiled.as_ref());
        if serde_json::to_string(&profiled.receipt).expect("serializes")
            != serde_json::to_string(&repeat.receipt).expect("serializes")
        {
            failures.push(format!("{name}: repeated profiled runs differ"));
        }
        if full.projection != expected["strategies"]["full_context"] {
            failures.push(format!("{name} full_context: projection differs"));
        }
        if profiled.projection != expected["strategies"]["profiled"] {
            failures.push(format!("{name} profiled: projection differs"));
        }
        if profiled.messages != expected["messages"] {
            failures.push(format!("{name} profiled: messages differ"));
        }
        if profiled.citations != expected["citations"] {
            failures.push(format!("{name} profiled: citations differ"));
        }
        if profiled.receipt.outcome == Outcome::Blocked
            && expected["strategies"]["profiled"]["outcome"] != json!("blocked")
        {
            failures.push(format!(
                "{name}: blocked without an expected blocked outcome"
            ));
        }
    }
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}

#[test]
fn invalid_fixtures_are_rejected_with_their_intended_codes() {
    let manifest = read_value("manifest.json");
    let mut failures: Vec<String> = Vec::new();
    for (name, intent) in manifest["invalid"].as_object().expect("invalid map") {
        let expected_layer = intent["layer"].as_str().expect("layer is text");
        let expected_code = intent["code"].as_str().expect("code is text");
        let expected_item: Option<String> = intent["item_id"].as_str().map(str::to_owned);
        match load_request(&fixture(&format!("requests/{name}.json"))) {
            Ok(_) => failures.push(format!("{name}: accepted")),
            Err(error) => {
                let (layer, code, item_id) = rejection_of(&error);
                if layer != expected_layer || code != expected_code || item_id != expected_item {
                    failures.push(format!("{name}: observed {layer}/{code}/{item_id:?}"));
                }
            }
        }
    }
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}
