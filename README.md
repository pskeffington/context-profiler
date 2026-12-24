# Context Profiler

Deterministic context budgeting and assembly for local language models. Context Profiler reserves output capacity, retains mandatory constraints, compacts duplicate or superseded context, ranks optional evidence, and produces auditable context receipts and strategy comparisons.

## Engineering status

Version 0.1.0 · M01.3 · Native qualification evidence recorded; checkpoint closeout pending.

The repository contains the macOS ARM64 qualification record associated with source checkpoint [`d6590dd`](https://github.com/pskeffington/context-profiler/commit/d6590ddc93dc62ea8fc997698ab49016a379ef68), using Rust and Cargo 1.100.1. The recorded 2026-12-23/24 session reports the following results; these are historical artifacts, not a new execution at the current HEAD.

| Check | Recorded outcome | Evidence |
|---|---|---|
| Native qualification runner | 23 PASS, 0 failures or skips | [Summary](evidence/native/summary.tsv) |
| Debug and release compilation | PASS | [Debug](evidence/native/build_debug.log), [release](evidence/native/build_release.log) |
| Formatting and strict Clippy | PASS | [Format](evidence/native/fmt_check.log), [Clippy](evidence/native/clippy.log) |
| Rust integration tests | 25 passed, 0 failed | [Test log](evidence/native/test.log) |
| SQLite and deterministic CLI output | PASS | [Summary](evidence/native/summary.tsv) |
| Rust fixture agreement with Python oracle | PASS in recorded test suite | [Qualification tests](evidence/native/test.log) |
| Tokenizer mock and wire checks | PASS | [Tokenizer checks](evidence/native/py_tokenizer.log) |
| JSON Schema and Python oracle | PASS | [Contracts](evidence/native/py_contracts.log), [oracle](evidence/native/py_oracle.log) |

Formal gate reconciliation, validation record refresh and M01.3 archive verification remain pending. [CHECKPOINT.json](CHECKPOINT.json) and [validation record](docs/VALIDATION.md) retain earlier blocked-state entries pending closeout. M02 is not started.

## Architecture

![Context Profiler component architecture](docs/architecture.svg)

| Component | Responsibility |
|---|---|
| Ingestion and compaction | Validate input, group context, identify duplicates and superseded units |
| Measurement | Estimate tokens or request isolated-segment counts from llama.cpp and vLLM |
| Relevance and budget | Rank evidence, reserve capacity and admit mandatory units before optional units |
| Assembly and prefix | Preserve roles and trust boundaries, construct messages and predict prefix reuse |
| Audit and receipts | Check retention, content, order and budget; serialize decisions |
| Storage and evaluation | Persist experiments in SQLite and compare context strategies |

See [architecture](docs/ARCHITECTURE.md), [specification](docs/SPECIFICATION.md) and [integration boundaries](docs/INTEGRATION.md).

## Build and run

Requirements: Rust/Cargo, C compiler for bundled SQLite, Python 3, Node.js and AJV 6 for Draft-07 validation. Dependency versions are recorded in [Cargo.lock](Cargo.lock).

```sh
cargo build --locked
cargo build --locked --release
cargo test --locked
cargo run --locked -- --help
```

The CLI exposes `profile`, `compare` and `migrate`.

```sh
cargo run --locked -- migrate --database experiments.sqlite
cargo run --locked -- profile --request request.json --context-out context.json
cargo run --locked -- compare --tasks fixtures/tasks --database experiments.sqlite --experiment m01
```

Use a request conforming to the schemas in [contracts/](contracts/); example inputs are in [fixtures/](fixtures/).

## Reproduce qualification

```sh
npm install --global ajv@6.15.0
bash tools/qualify/run_native_gates.sh
```

The runner applies formatting, executes native builds and tests, checks CLI determinism and migrations, and runs independent Python and schema validators. Results are written to `evidence/native/`. See [BUILD.md](BUILD.md) for prerequisites and CLI exit codes.

## Repository layout

| Path | Contents |
|---|---|
| `src/` | Rust library and CLI |
| `tests/` | Native integration and qualification tests |
| `contracts/`, `fixtures/` | Versioned schemas, test inputs and oracle expectations |
| `migrations/` | SQLite schema migrations |
| `tools/oracle/` | Independent Python reference implementation |
| `tools/validate/`, `tools/qualify/` | Validation and native qualification |
| `tools/package/` | Archive construction and verification |
| `docs/`, `evidence/` | Technical documentation and recorded verification |

## Limitations

- Token totals use estimates or isolated-segment counts plus framing assumptions. The 15% safety margin is not empirically calibrated.
- Live llama.cpp and vLLM tokenizer qualification and rendered-prompt measurement remain outstanding.
- Mandatory status and measured framing assertions originate from the caller.
- Lexical relevance is limited to word overlap unless external scores are supplied. Greedy selection is not guaranteed optimal.
- Prefix reuse is predicted, not an observed cache hit. Answer quality, inference latency and rendered-context token counts are not measured.

See [ROADMAP.md](ROADMAP.md) for milestone sequencing.

## Contributing and deployment

See [CONTRIBUTING.md](CONTRIBUTING.md), [deployment plan](docs/DEPLOYMENT.md), [machine-readable deployment plan](docs/deployment-plan.json) and [llms.txt](llms.txt).
