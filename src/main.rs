use std::num::NonZeroU64;
use std::path::PathBuf;
use std::process::ExitCode;

use clap::{Args, Parser, Subcommand, ValueEnum};

use context_profiler::audit::{audit_context, list_violations};
use context_profiler::contract::{Outcome, Receipt, Strategy};
use context_profiler::encoding::{compact_json, pretty_json, read_json, write_text};
use context_profiler::error::ProfilerError;
use context_profiler::evaluation::{compare_tasks, load_tasks};
use context_profiler::ingestion::load_request;
use context_profiler::measurement::{
    HeuristicCounter, ServerCounter, ServerProtocol, TokenCounter,
};
use context_profiler::pipeline::run_strategy;
use context_profiler::storage::ExperimentStore;

const EXIT_BLOCKED: u8 = 3;
const EXIT_REJECTED: u8 = 4;

#[derive(Parser)]
#[command(
    version,
    about = "Deterministic context profiler for local language models"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    #[command(about = "Assemble one request within its token budget and print the receipt")]
    Profile(ProfileArguments),
    #[command(about = "Compare full and profiled contexts over a task directory")]
    Compare(CompareArguments),
    #[command(about = "Create or upgrade an experiment database")]
    Migrate(MigrateArguments),
}

#[derive(Args)]
struct ProfileArguments {
    #[arg(long)]
    request: PathBuf,
    #[arg(long)]
    previous_receipt: Option<PathBuf>,
    #[arg(long)]
    context_out: Option<PathBuf>,
    #[command(flatten)]
    counter: CounterArguments,
}

#[derive(Args)]
struct CompareArguments {
    #[arg(long)]
    tasks: PathBuf,
    #[arg(long, requires = "experiment")]
    database: Option<PathBuf>,
    #[arg(long, requires = "database")]
    experiment: Option<String>,
    #[command(flatten)]
    counter: CounterArguments,
}

#[derive(Args)]
struct MigrateArguments {
    #[arg(long)]
    database: PathBuf,
}

#[derive(Args)]
struct CounterArguments {
    #[arg(long, value_enum, default_value_t = CounterKind::Heuristic)]
    counter: CounterKind,
    #[arg(long, default_value = "4")]
    bytes_per_token: NonZeroU64,
    #[arg(long)]
    counter_url: Option<String>,
    #[arg(long)]
    counter_model: Option<String>,
}

#[derive(Clone, Copy, PartialEq, Eq, ValueEnum)]
enum CounterKind {
    Heuristic,
    LlamaCpp,
    Vllm,
}

fn main() -> ExitCode {
    let result = match Cli::parse().command {
        Command::Profile(arguments) => run_profile(&arguments),
        Command::Compare(arguments) => run_compare(&arguments),
        Command::Migrate(arguments) => run_migrate(&arguments),
    };
    result.unwrap_or_else(|error| {
        eprintln!("error: {error}");
        ExitCode::FAILURE
    })
}

fn run_profile(arguments: &ProfileArguments) -> Result<ExitCode, ProfilerError> {
    let request = load_request(&arguments.request)?;
    let previous: Option<Receipt> = arguments
        .previous_receipt
        .as_ref()
        .map(|path| read_json(path))
        .transpose()?;
    let counter = connect_counter(&arguments.counter)?;
    let profile = run_strategy(
        Strategy::Profiled,
        &request,
        counter.as_ref(),
        previous.as_ref(),
    )?;
    if let Some(context) = &profile.context {
        let audit = audit_context(&request, context, &profile.receipt, counter.as_ref())?;
        let violations = list_violations(&audit, profile.receipt.outcome);
        if !violations.is_empty() {
            return Err(ProfilerError::AuditFailed(violations.join("; ")));
        }
        if let Some(path) = &arguments.context_out {
            write_text(path, &pretty_json("assembled context", context)?)?;
        }
    }
    print!("{}", pretty_json("receipt", &profile.receipt)?);
    if profile.receipt.outcome == Outcome::Blocked {
        eprintln!("blocked: mandatory context exceeds the input capacity");
        return Ok(ExitCode::from(EXIT_BLOCKED));
    }
    Ok(ExitCode::SUCCESS)
}

fn run_compare(arguments: &CompareArguments) -> Result<ExitCode, ProfilerError> {
    let tasks = load_tasks(&arguments.tasks)?;
    let counter = connect_counter(&arguments.counter)?;
    let comparison = compare_tasks(&tasks, counter.as_ref())?;
    let mut is_reproducible = true;
    if let (Some(path), Some(experiment)) = (&arguments.database, &arguments.experiment) {
        let record = ExperimentStore::open(path)?.record(experiment, &comparison)?;
        is_reproducible = record.reproduced != Some(false);
        eprintln!("{}", compact_json("run record", &record)?);
    }
    print!("{}", pretty_json("comparison report", &comparison.report)?);
    if comparison.report.acceptance.passed() && is_reproducible {
        Ok(ExitCode::SUCCESS)
    } else {
        Ok(ExitCode::from(EXIT_REJECTED))
    }
}

fn run_migrate(arguments: &MigrateArguments) -> Result<ExitCode, ProfilerError> {
    let store = ExperimentStore::open(&arguments.database)?;
    println!("{}", store.schema_version()?);
    Ok(ExitCode::SUCCESS)
}

fn connect_counter(arguments: &CounterArguments) -> Result<Box<dyn TokenCounter>, ProfilerError> {
    let protocol = match arguments.counter {
        CounterKind::Heuristic => {
            return Ok(Box::new(HeuristicCounter::new(arguments.bytes_per_token)));
        }
        CounterKind::LlamaCpp => ServerProtocol::LlamaCpp,
        CounterKind::Vllm => ServerProtocol::Vllm,
    };
    let url = arguments
        .counter_url
        .as_deref()
        .ok_or(ProfilerError::MissingCounterOption("--counter-url"))?;
    let model = arguments
        .counter_model
        .as_deref()
        .ok_or(ProfilerError::MissingCounterOption("--counter-model"))?;
    Ok(Box::new(ServerCounter::connect(protocol, url, model)?))
}
