use context_profiler::audit::{audit_context, list_violations};
use context_profiler::contract::Strategy;
use context_profiler::evaluation::{compare_tasks, load_tasks};
use context_profiler::ingestion::load_request;
use context_profiler::measurement::HeuristicCounter;
use context_profiler::pipeline::run_strategy;
use context_profiler::storage::ExperimentStore;
use std::num::NonZeroU64;
use std::path::PathBuf;

fn fixture(relative: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("fixtures")
        .join(relative)
}

fn counter() -> HeuristicCounter {
    HeuristicCounter::new(NonZeroU64::new(4).expect("nonzero"))
}

#[test]
fn clean_assembly_has_no_audit_violations() {
    let request = load_request(&fixture("requests/basic_profile.json")).expect("normalizes");
    let profile = run_strategy(Strategy::Profiled, &request, &counter(), None).expect("runs");
    let context = profile.context.expect("assembled");
    let audit =
        audit_context(&request, &context, &profile.receipt, &counter()).expect("audit runs");
    assert!(list_violations(&audit, profile.receipt.outcome).is_empty());
    assert!(audit.mandatory.lost.is_empty());
    assert!(audit.role_changes.is_empty());
    assert!(audit.content_changes.is_empty());
}

#[test]
fn removing_a_mandatory_message_is_detected() {
    let request = load_request(&fixture("requests/basic_profile.json")).expect("normalizes");
    let profile = run_strategy(Strategy::Profiled, &request, &counter(), None).expect("runs");
    let mut context = profile.context.expect("assembled");
    context.messages.remove(0);
    let audit =
        audit_context(&request, &context, &profile.receipt, &counter()).expect("audit runs");
    assert!(audit
        .mandatory
        .lost
        .iter()
        .any(|identifier| identifier == "sys"));
    assert!(!list_violations(&audit, profile.receipt.outcome).is_empty());
}

#[test]
fn altering_message_content_is_detected() {
    let request = load_request(&fixture("requests/basic_profile.json")).expect("normalizes");
    let profile = run_strategy(Strategy::Profiled, &request, &counter(), None).expect("runs");
    let mut context = profile.context.expect("assembled");
    context.messages[1].content.push_str(" tampered");
    let audit =
        audit_context(&request, &context, &profile.receipt, &counter()).expect("audit runs");
    assert!(audit
        .content_changes
        .iter()
        .any(|identifier| identifier == "h1-user"));
}

#[test]
fn comparison_records_reproduce_and_all_tasks_pass_acceptance() {
    let tasks = load_tasks(&fixture("tasks")).expect("tasks load");
    let comparison = compare_tasks(&tasks, &counter()).expect("comparison runs");
    assert!(
        comparison.report.acceptance.passed(),
        "acceptance: {:?}",
        comparison.report.acceptance
    );
    let mut store = ExperimentStore::open_in_memory().expect("in-memory store");
    assert_eq!(store.schema_version().expect("version"), 2);
    let first = store.record("m01", &comparison).expect("first record");
    assert_eq!(first.reproduced, None);
    let second = store.record("m01", &comparison).expect("second record");
    assert_eq!(second.reproduced, Some(true));
    assert_eq!(first.experiment_version, second.experiment_version);
}
