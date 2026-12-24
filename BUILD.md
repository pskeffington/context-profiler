# Build and verification guide

Status: `IMPLEMENTED_UNVERIFIED`. The Rust crate has not been compiled. The Python tools and SQL have been executed; see `docs/VALIDATION.md`.

## Requirements

Rust and Cargo, edition 2021. The toolchain version was not determined; use a current stable release. A C compiler is required because `rusqlite` builds its bundled SQLite. Network access is required for the first build to resolve crates. Integration tests bind to 127.0.0.1 only.

Dependencies (`Cargo.toml`): `clap` 4.5 (derive), `rusqlite` 0.37 (bundled), `serde` 1.0 (derive), `serde_json` 1.0, `sha2` 0.10, `thiserror` 2.0, `ureq` 3.0 (json feature, default features off).

Python 3.12 standard library for `tools/`. Node.js with ajv 6 for `tools/validate/validate_contracts.js` (`NODE_PATH` must point to the ajv installation).

## Native build (not yet executed)

```sh
cargo generate-lockfile
cargo fmt --check
cargo build
cargo build --release
cargo clippy --all-targets -- -D warnings
cargo test
```

Record the output of each command, the toolchain version, and the exit codes in `docs/VALIDATION.md` before claiming any gate.

## Tests

| File | Coverage | Status |
|---|---|---|
| `tests/qualification.rs` | Every valid fixture against the oracle; every invalid fixture against its intended code; repeat determinism | not executed |
| `tests/invariants.rs` | 150 seeded random requests against profiler invariants and audit | not executed |
| `tests/budget_and_bounds.rs` | Bound examples, exact capacity boundary, zero-utility rule, recency, canonicalization, prefix hashing | not executed |
| `tests/audit_and_storage.rs` | Clean audit, tamper detection, comparison acceptance, database reproduction | not executed |
| `tests/cli.rs` | Exit codes 0, 1, 2, 3; previous-receipt round trip; migrate and compare | not executed |
| `tests/tokenizer_adapters.rs` | llama.cpp and vLLM request payloads, responses, model refusal, via a loopback mock server | not executed |

## Independent checks (executed)

```sh
python3 tools/fixtures/build_fixtures.py
python3 tools/oracle/regenerate_expected.py
cd tools/oracle && python3 -m unittest discover -s . -p 'test_*.py' -v
python3 tools/validate/sqlite_migration_check.py
python3 tools/contracts/build_schemas.py
NODE_PATH=/path/to/node_modules node tools/validate/validate_contracts.js
python3 tools/package/build_archive.py
```

`tools/rustcheck/rparser.py` checks syntax only. It is not a compiler and does not establish that any Rust code compiles.

## Exit codes of the CLI

`profile` and `compare` return 0 on success, 1 on error, 2 on invalid arguments (clap), 3 when mandatory context exceeds capacity, and 4 when a comparison does not pass acceptance.

## Native qualification runner

From the archive root, with `cargo` on PATH:

```sh
bash tools/qualify/run_native_gates.sh
```

The runner generates `Cargo.lock` if it is absent, applies `cargo fmt` and records the changes in `evidence/native/fmt_changes.diff`, runs Clippy with `-D warnings`, builds debug and release, runs the test suite, checks migrations and profile output repeatability through the CLI, and reruns the Python validators. It writes `evidence/native/summary.tsv` and exits nonzero if any gate fails or is blocked.

Status: untested. Its toolchain check was executed in this environment and reported `BLOCKED` with exit code 2.


## M01.3 remediation (pending native rerun)

The reported macOS run built debug and release and passed 25 Rust tests, but strict Clippy and Python dispatch failed. These are historical user-reported results, not acceptance evidence for this revision. The checked division lint and shifted gate arguments are corrected. The runner now supports macOS checksum tooling, detects missing fixture enumeration, preserves argument boundaries, and treats unavailable AJV as blocking. Run the full runner again; M02 remains gated.

Install the Draft-07 validator with `npm install --global ajv@6.15.0`. The runner discovers the global npm directory or accepts `AJV_NODE_PATH` explicitly.

The existing SHA256SUMS describes the prior archive; regenerate it before packaging M01.3.
