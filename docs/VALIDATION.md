# Validation record, M01.1

This record separates what was executed from what was not. Each execution entry cites its log in `evidence/`, which contains the exact command, output, and exit code. Each claim carries a label from the key at the top of `docs/SPECIFICATION.md` (`P`, `N`, `E`, `I`, `S`).

## Environment

| Item | Value |
|---|---|
| Host | Linux 6.18, x86_64, 1 CPU, 3.9 GiB memory |
| Python | 3.12.3 (standard library; `sqlite3` linked to SQLite 3.45.1) |
| Node.js | 22.24.0 with ajv 6.15.0 (draft-07 only) |
| Graphviz | 2.43.0 |
| Rust toolchain | none present; no Rust compiler found on the filesystem |
| Network | DNS resolution fails for `static.rust-lang.org` and `index.crates.io` (`evidence/toolchain_probe.txt`) |

## Gate status

| Gate | Requirement | Status | Basis |
|---|---|---|---|
| G01 | Native debug and release builds pass | BLOCKED | No toolchain; network disabled. Not attempted. |
| G02 | Formatting and Clippy pass | BLOCKED | As G01. |
| G03 | Nonempty automated test suite passes | BLOCKED for the Rust suite | Six Rust test files (16 tests) written, not executed. The Python reference suite passes 20 of 20. |
| G04 | SQLite migrations execute successfully | PARTIAL | Both migrations execute on SQLite 3.45.1 through Python, with 21 of 21 checks passing. The Rust migration runner, which uses the bundled SQLite of `rusqlite` 0.37, has not run. |
| G05 | Repeated fixed-input outputs are deterministic | NOT DEMONSTRATED for Rust | Oracle repeat runs are identical on 12 fixtures and 200 random requests `[N]`. Rust repeat test written, not executed. |
| G06 | Zero mandatory constraint losses in tested cases | NOT DEMONSTRATED for Rust | Oracle: zero losses across 212 cases `[N]`. Rust audit and invariant tests written, not executed. |
| G07 | Zero unauthorized role changes | NOT DEMONSTRATED for Rust | Oracle copies roles from input, so this holds by construction; it is not tested separately. Rust audit test written, not executed. |
| G08 | Token budgets independently verified | PARTIAL | Oracle budget arithmetic checked by hand on `basic_profile`, `margin_profile`, and both boundary fixtures `[N]`. Rust comparison against the oracle not executed. |
| G09 | Unmeasured metrics explicitly identified | NOT DEMONSTRATED | Contract defined: receipts carry an `unmeasured` list, and the prefix record sets `cache_hit` to `not_measured`. No executed receipt has been inspected. |
| G10 | Clean archive extraction and checksum verification | Verified at packaging | `tools/package/build_archive.py` extracts the archive into a temporary directory and checks file list, checksums, and content. Its output is reported with the delivery, because a record inside the archive cannot describe the archive that contains it. |

## Executed checks

| Check | Command | Result | Evidence |
|---|---|---|---|
| Fixture generation | `tools/fixtures/build_fixtures.py` | Exit 0. 12 valid requests, 7 tasks, 19 invalid requests, tokenizer payloads. | `evidence/fixture_and_oracle_generation.txt` |
| Oracle expectations | `tools/oracle/regenerate_expected.py` | Exit 0. Each invalid fixture produced its intended layer, code, and item identifier: 0 mismatches. | same |
| Oracle unit and property tests | `python3 -m unittest discover -s . -p 'test_*.py' -v` in `tools/oracle` | Exit 0. 20 tests pass. | `evidence/oracle_unittest.txt` |
| Greedy against brute force | inside the oracle suite | 240 of 242 feasible seeded instances attained the optimum `[E]` | same |
| SQLite migrations | `tools/validate/sqlite_migration_check.py` | Exit 0. 21 of 21 checks pass: schema version 2, idempotent reapplication, 18 constraint rejections, cascade deletion. | `evidence/sqlite_migration_check.json`, `.exit` |
| Contract validation | `tools/validate/validate_contracts.js` with ajv 6 | Exit 0. 12 valid requests, 7 tasks, and 31 expectations validate. Only `invalid_schema` fails the request schema, as designed. | `evidence/contract_validation.json`, `.exit` |
| Rust syntax scan | `rparser.py` over 20 source and 6 test files | 26 files parse. This checks syntax only; it does not type-check or borrow-check. | `evidence/rust_syntax_scan.txt` |
| Architecture rendering | `dot -Tsvg docs/architecture.dot` | Exit 0. 18 nodes. | `docs/architecture.svg` |
| Toolchain probe | `curl` and filesystem search | No toolchain; DNS failures. | `evidence/toolchain_probe.txt` |

## Worked checks (hand verification)

Hand calculation for `basic_profile`: 40 bytes give 10 tokens and a 12-token charge. Evidence `ev-1` is 200 bytes of passage inside a 56-byte envelope, so it is 256 bytes, 64 tokens, and a 66-token charge. Mandatory charges total 34 of the 157 available, leaving 123. Greedy admits `h1` (44) and `ev-1` (66), leaving 13. The fractional bound adds 13 of `tool-search` (300000 × 13 / 32 = 121875) to 1466666, giving 1588541. The gap is 10⁶ × 121875 / 1588541 = 76721. Each value matches the oracle output `[N]`.

Boundary: `exact_boundary` has mandatory charges of 24 equal to capacity 24 and assembles. `one_short_boundary` has capacity 23 and blocks `[N]`.

Margin: 10 tokens with margin 150000 gives ⌈11.5⌉ = 12 padded tokens and a 14-token charge. The 5-token current request gives ⌈5.75⌉ = 6 and an 8-token charge `[N]`.

## Defects found in M01 and corrected

| Id | Defect | Correction | Verification status |
|---|---|---|---|
| F1 | Zero-utility optional units could fill leftover capacity (`src/budget.rs`). | Eligibility threshold is `max(tau, 1)`; the reason is `below_minimum_utility`. | Oracle test and fixture `zero_utility`; Rust test `zero_utility_units_are_excluded_even_with_spare_capacity`. Not compiled. |
| F2 | Query terms appearing in no document inflated lexical normalization (`src/relevance.rs`). | Such terms are ignored. | Oracle test `test_lexical_scores_follow_document_frequency_weights` `[N]`. Not compiled. |
| F3 | Per-task token reduction divided by zero when the full-context count was zero (`src/evaluation.rs`). | Returns no value in that case. | No test reaches a zero count; guard unexercised. |
| F4 | The server counter's exactness label did not state its scope (`src/measurement.rs`). | Parameter string records `scope=isolated_segment`. | Label change only. |

## Limitations of this validation

1. The oracle was written by the same author as the Rust implementation and shares its assumptions. It is an independent computation of the specification, not an independent team's review. A discrepancy between the two is informative; agreement is weaker evidence than it appears.
2. The Python tests exercise the oracle, not the Rust code. No executed evidence yet shows that the Rust crate computes the same values.
3. Random tests use synthetic vocabulary and small instances. They do not measure real workloads.
4. Tokenizer adapter fixtures are controlled payloads written from the published request and response formats. The token identifiers in them are synthetic. No live server was contacted.
5. The 15 percent margin is a placeholder, not a validated error bound.

## Next steps required to close G01 to G03

1. Provide a Rust toolchain, or enable network access to `static.rust-lang.org`, `index.crates.io`, and `static.crates.io` for an organization owner to approve.
2. Run the commands in `BUILD.md`, record toolchain version, exit codes, and output in `evidence/`.
3. Fix any compilation errors. Each correction must be recorded in `docs/CHANGELOG.md`.
4. Run the Rust test suite. A failing `qualification` test is a discrepancy to investigate against the oracle, not a reason to edit the expectations.
5. Run the Rust tests against the oracle expectations, then update the gate table.
