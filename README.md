# Context Profiler

A deterministic context budgeting and assembly tool for local language models. It measures candidate context, reserves output capacity, keeps mandatory constraints, selects optional evidence within the remaining budget, and writes a receipt that records every decision.

## Status

Milestone M01.2, `IMPLEMENTED_UNVERIFIED`. Native qualification is blocked: no Rust toolchain is available in the development environment. `tools/qualify/run_native_gates.sh` runs the native gates when a toolchain is present.

- The Rust crate has not been compiled. Compilation, the test suite, and the lint gates are blocked: no Rust toolchain is available in the development environment, and network access is disabled there. See `docs/VALIDATION.md`.
- The independent Python oracle, the SQLite migrations, and the JSON Schemas have been executed and pass their checks.
- Token counts are estimates (UTF-8 bytes divided by four, with a placeholder margin). Exact tokenizer adapters exist for llama.cpp and vLLM but have not been run against a live server.
- Answer quality, observed cache hits, and inference latency are not measured. Receipts report them as not measured.

## Layout

| Path | Contents |
|---|---|
| `src/` | Rust library and CLI: ingestion, compaction, relevance, budget, assembly, audit, measurement, storage, evaluation |
| `tests/` | Rust integration tests (not yet executed) |
| `migrations/` | SQLite migrations for experiment records |
| `contracts/` | JSON Schemas for requests, tasks, assembled contexts, receipts, comparison reports, and oracle expectations |
| `fixtures/` | Requests, tasks, tokenizer adapter payloads, oracle expectations, and the manifest of intended outcomes |
| `tools/oracle/` | Independent reference implementation and its tests |
| `tools/fixtures/` | Fixture generator |
| `tools/contracts/` | Schema generator |
| `tools/validate/` | SQLite and contract validation |
| `tools/package/` | Archive builder with checksum and extraction verification |
| `docs/` | Specification, validation record, architecture, integration boundaries, changelog |

## Commands

See `BUILD.md`. In short: `cargo build` and `cargo test` for the Rust crate; `python3 -m unittest` in `tools/oracle` for the reference; `python3 tools/validate/sqlite_migration_check.py` for migrations.

## Limitations

The known limitations are listed in `CHECKPOINT.json`. The most important are: no compilation has occurred; the margin is a placeholder; mandatory status is supplied by the caller; relevance is lexical unless the caller supplies scores; the greedy selection is not optimal in general, and the reported gap is an upper bound on the shortfall, not a measurement of it.


## M01.3 remediation (pending native rerun)

The reported macOS run built debug and release and passed 25 Rust tests, but strict Clippy and Python dispatch failed. These are historical user-reported results, not acceptance evidence for this revision. The checked division lint and shifted gate arguments are corrected. The runner now supports macOS checksum tooling, detects missing fixture enumeration, preserves argument boundaries, and treats unavailable AJV as blocking. Run the full runner again; M02 remains gated.
