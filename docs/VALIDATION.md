# Validation record, M01.2

Status: `IMPLEMENTED_UNVERIFIED`. Native qualification is blocked: no Rust toolchain is available in the development environment and DNS resolution for crate and toolchain hosts fails. This record separates executed checks from checks that have not run. Every executed check cites its evidence file. Labels follow the key at the top of `docs/SPECIFICATION.md`.

## Environment

| Item | Value |
|---|---|
| Host | Linux 6.18, x86_64 |
| Python | 3.12.3; `sqlite3` linked to SQLite 3.45.1 |
| Node.js | 22.24.0 with ajv 6.15.0 (draft-07 only) |
| Rust toolchain | none: `cargo` and `rustc` not on PATH; no rustup or cargo home directories |
| Network | `static.rust-lang.org` and `index.crates.io` do not resolve (`evidence/toolchain_probe_m012.txt`) |

## Gate status

| Gate | Requirement | Status | Basis |
|---|---|---|---|
| G01 | Native debug and release builds pass | BLOCKED | No `cargo`. `Cargo.lock` not generated. Runner `tools/qualify/run_native_gates.sh` reports BLOCKED (`evidence/native` not produced in this environment). |
| G02 | Formatting and Clippy pass | BLOCKED | Not run. The static import check (below) is not a substitute for Clippy. |
| G03 | Nonempty automated test suite passes | BLOCKED | 25 Rust test functions in 6 files, none executed. Python oracle suite: 20 of 20 OK. |
| G04 | SQLite migrations execute successfully | PARTIAL | Migrations execute on SQLite 3.45.1 (21 of 21 checks). Persistence mirror: 16 of 16. The Rust migration runner has not executed. |
| G05 | Repeated fixed-input outputs are deterministic | PARTIAL | Python regeneration is byte-identical across two fresh copies (85 files). The CLI repeat-run and Rust determinism tests are written but not executed. |
| G06 | Zero mandatory constraint losses in tested cases | NOT DEMONSTRATED (Rust) | Oracle invariant test: 200 seeded random requests, no losses. The 12 valid fixtures were compared with stored expectations, not separately checked for retention. Rust audit tests not executed. |
| G07 | Zero unauthorized role changes | NOT DEMONSTRATED (Rust) | The oracle copies roles from input, so the property holds by construction there. Rust audit test not executed. |
| G08 | Token budgets independently verified | PARTIAL | Oracle arithmetic verified by hand on the fixtures (M01.1). Rust agreement with the oracle not executed. Contract validation from M01.1 carried forward: inputs are unchanged (determinism check). |
| G09 | Unmeasured metrics explicitly identified | PARTIAL | `rendered_context_tokens` added to the receipt's unmeasured list (U1). No Rust receipt has been produced; the runner checks for the entry. |
| G10 | Clean archive extraction and checksum verification | Verified at packaging | See the packaging summary for the M01.2 archive. |

## Executed checks

| Check | Command | Result | Evidence |
|---|---|---|---|
| Static name and import check | `tools/review/static_check.py` | 26 files, 153 crate public names, 0 findings, 0 lexer rejections | `evidence/static_check_after.json` |
| Static check negative controls | planted errors in a scratch copy | duplicate import, unresolved module, unused import, unresolved function, unresolved name: all detected | recorded in the M01.2 changelog |
| SQLite migrations | `tools/validate/sqlite_migration_check.py` | 21 of 21 on SQLite 3.45.1; 14 of those are constraint rejections | `evidence/sqlite_migration_check.json` |
| SQLite persistence (mirror) | `tools/validate/sqlite_persistence_check.py` | 16 of 16: tamper detection, newer-schema refusal, reproduction flags, cascade, determinism, versioning | `evidence/sqlite_persistence_check.json`; `rust_executed: false` |
| Tokenizer wire conformance | `tools/validate/tokenizer_conformance.py` | 29 of 29 against documented formats, fixtures and adapter source; negative control (`add_special` set to true) fails exactly `llamacpp_sends_add_special_false` | `evidence/tokenizer_conformance.json`; no server contacted |
| Regeneration determinism | `tools/validate/determinism_check.py` | 85 fixture and schema files: matches committed baseline; two fresh regenerations identical | `evidence/determinism_check.json` |
| Oracle suite | `python3 -m unittest` in `tools/oracle` | 20 tests, OK | `evidence/oracle_unittest.txt` |

Interpretation: the SQLite and persistence checks test the schema and a Python mirror of `src/storage.rs`. The tokenizer check tests the adapter's wire fields as text, against documented formats. The static check is lexical. None of these executes Rust.

## Rust test inventory (not executed)

| File | Test functions |
|---|---|
| `tests/audit_and_storage.rs` | 4 |
| `tests/budget_and_bounds.rs` | 7 |
| `tests/cli.rs` | 8 |
| `tests/invariants.rs` | 1 |
| `tests/qualification.rs` | 2 |
| `tests/tokenizer_adapters.rs` | 3 |
| Total | 25 |

## Corrections to earlier records

| Earlier statement | Correct statement |
|---|---|
| "Six Rust test files (16 tests)" (M01.1) | 25 test functions in 6 files. The M01.1 count was taken before two files were written. |
| "18 constraint rejections" (M01.1) | 14 constraint rejections among 21 checks. |
| "Oracle: zero losses across 212 cases" (M01.1) | Zero losses across 200 seeded random requests. The 12 valid fixtures were checked for equality with stored expectations. |
| Migration checker hashed decoded text (M01.1) | Now hashes raw file bytes, the same bytes `include_str!` embeds. No effect on the current LF-terminated files. |

## Source changes in M01.2 (uncompiled)

| Id | File | Change | Effect |
|---|---|---|---|
| D2 | `src/measurement.rs` | Server isolated-segment counts are labelled `approximate` (previously `exact`). | The safety margin now applies to these counts. Receipts no longer describe isolated-segment totals as exact. |
| U1 | `src/pipeline.rs` | `rendered_context_tokens` added to the unmeasured list. | Receipts state that no rendered-prompt count is measured. |

Both edits were applied with exact-match assertions and confirmed by a diff against M01.1. Neither has been compiled.

## Defects and open issues

1. The Rust crate has never been compiled. Compile errors are possible in any file, including the two edits above.
2. The static check cannot detect type, borrow, trait-bound or lifetime errors. Passing it is not compilation.
3. No rendered-context measurement exists. Totals are sums of isolated-segment counts plus assumed framing. This is reported as not measured (U1); implementing it is deferred to M02.
4. The framing basis `measured` is accepted as a caller assertion. The profiler does not verify it.
5. The CLI exposes profiled receipts only. Full-context receipts are checked only by the Rust test suite.
6. Agreement between the Rust implementation and the Python oracle has not been demonstrated.
7. Tokenizer adapters have not been run against a live llama.cpp or vLLM server.
8. The 150000 ppm approximation margin is a placeholder, not a measured error bound.
9. `Cargo.lock` is absent. It cannot be generated without network access.
10. Clippy and rustfmt have not run.

## Closing the blocked gates

From the archive root, on a machine with a Rust toolchain:

```sh
bash tools/qualify/run_native_gates.sh
```

Return `evidence/native/` with `summary.tsv`. The runner was not executed beyond its toolchain check, because cargo is unavailable here; its syntax was checked with `bash -n`. It applies formatting to `src` and `tests`, and records the changes in `fmt_changes.diff`.


## M01.3 remediation (pending native rerun)

The reported macOS run built debug and release and passed 25 Rust tests, but strict Clippy and Python dispatch failed. These are historical user-reported results, not acceptance evidence for this revision. The checked division lint and shifted gate arguments are corrected. The runner now supports macOS checksum tooling, detects missing fixture enumeration, preserves argument boundaries, and treats unavailable AJV as blocking. Run the full runner again; M02 remains gated.
