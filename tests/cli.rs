use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

fn fixture(relative: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("fixtures")
        .join(relative)
}

fn run(arguments: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_context-profiler"))
        .args(arguments)
        .output()
        .expect("binary executes")
}

fn code(output: &Output) -> i32 {
    output.status.code().expect("process exits normally")
}

fn scratch(name: &str) -> PathBuf {
    let directory = std::env::temp_dir().join(format!(
        "context-profiler-tests-{}-{}",
        std::process::id(),
        name
    ));
    fs::create_dir_all(&directory).expect("scratch directory");
    directory
}

fn text_of(path: &Path) -> String {
    path.to_string_lossy().into_owned()
}

fn stderr_of(output: &Output) -> String {
    String::from_utf8_lossy(&output.stderr).into_owned()
}

#[test]
fn migrate_reports_schema_version_two() {
    let database = text_of(&scratch("migrate").join("experiments.sqlite"));
    let output = run(&["migrate", "--database", database.as_str()]);
    assert_eq!(code(&output), 0, "{}", stderr_of(&output));
    assert_eq!(String::from_utf8_lossy(&output.stdout).trim(), "2");
}

#[test]
fn profile_accepts_the_basic_fixture() {
    let request = text_of(&fixture("requests/basic_profile.json"));
    let output = run(&["profile", "--request", request.as_str()]);
    assert_eq!(code(&output), 0, "{}", stderr_of(&output));
}

#[test]
fn profile_reports_blocked_mandatory_context_with_exit_three() {
    let request = text_of(&fixture("requests/blocked_mandatory.json"));
    let output = run(&["profile", "--request", request.as_str()]);
    assert_eq!(code(&output), 3, "{}", stderr_of(&output));
}

#[test]
fn profile_rejects_invalid_requests_with_exit_one() {
    let request = text_of(&fixture("requests/invalid_schema.json"));
    let output = run(&["profile", "--request", request.as_str()]);
    assert_eq!(code(&output), 1, "{}", stderr_of(&output));
}

#[test]
fn profile_without_a_request_is_a_usage_error() {
    let output = run(&["profile"]);
    assert_eq!(code(&output), 2, "{}", stderr_of(&output));
}

#[test]
fn profile_accepts_a_previous_receipt_for_prefix_reuse() {
    let directory = scratch("previous");
    let previous_request = text_of(&fixture("requests/prefix_reuse_previous.json"));
    let first = run(&["profile", "--request", previous_request.as_str()]);
    assert_eq!(code(&first), 0, "{}", stderr_of(&first));
    let receipt_path = directory.join("previous_receipt.json");
    fs::write(&receipt_path, &first.stdout).expect("receipt is written");
    let receipt = text_of(&receipt_path);
    let request = text_of(&fixture("requests/prefix_reuse.json"));
    let second = run(&[
        "profile",
        "--request",
        request.as_str(),
        "--previous-receipt",
        receipt.as_str(),
    ]);
    assert_eq!(code(&second), 0, "{}", stderr_of(&second));
    assert!(String::from_utf8_lossy(&second.stdout).contains("\"reusable_segments\": 3"));
}

#[test]
fn compare_refuses_an_empty_task_directory() {
    let tasks = text_of(&scratch("empty-tasks"));
    let output = run(&["compare", "--tasks", tasks.as_str()]);
    assert_eq!(code(&output), 1, "{}", stderr_of(&output));
}

#[test]
fn compare_records_the_fixture_tasks_and_passes_acceptance() {
    let database = text_of(&scratch("compare").join("experiments.sqlite"));
    let tasks = text_of(&fixture("tasks"));
    let output = run(&[
        "compare",
        "--tasks",
        tasks.as_str(),
        "--database",
        database.as_str(),
        "--experiment",
        "m01",
    ]);
    assert_eq!(code(&output), 0, "{}", stderr_of(&output));
    assert!(String::from_utf8_lossy(&output.stdout).contains("\"acceptance\""));
}
