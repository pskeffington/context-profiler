# Changelog

## M01.1 (development)

Status: `IMPLEMENTED_UNVERIFIED`. No Rust toolchain was available; no Rust code was compiled or executed in this milestone.

### Added

- `tools/oracle/context_oracle.py`: independent Python reference implementation of the specification in `docs/SPECIFICATION.md`. Standard library only.
- `tools/oracle/test_oracle.py`: 20 unit, fixture, and seeded randomized tests. All pass.
- `tools/oracle/regenerate_expected.py`: writes `fixtures/expected/` from the oracle and checks every invalid fixture against its intended code.
- `tools/fixtures/build_fixtures.py`: deterministic generator for request, task, and tokenizer fixtures. Records intended outcomes in `fixtures/manifest.json`.
- `tools/contracts/build_schemas.py`: generates six draft-07 JSON Schemas in `contracts/`.
- `tools/validate/sqlite_migration_check.py`: executes both migrations and 21 constraint checks.
- `tools/validate/validate_contracts.js`: validates fixtures and expectations against the schemas with ajv 6.
- Rust integration tests in `tests/`: `qualification.rs`, `invariants.rs`, `budget_and_bounds.rs`, `audit_and_storage.rs`, `cli.rs`, `tokenizer_adapters.rs`. Not compiled or executed.
- `docs/SPECIFICATION.md`, `docs/VALIDATION.md`, `docs/ARCHITECTURE.md`, `docs/INTEGRATION.md`, `docs/CHANGELOG.md`, `ROADMAP.md`, `AGENTS.md`, `README.md`.
- `tools/package/build_archive.py`: deterministic archive builder that excludes operating-system metadata and caches, and verifies the result by extraction.
- `tools/rustcheck/` is carried over from M01 unchanged except `rparser.py`, which now skips `json!` token trees so that the test files can be syntax-scanned. The scan is not a compiler.

### Changed (behavior)

- B1. Optional units with zero utility are excluded when `minimum_utility_ppm` is zero. Affected: `src/budget.rs`, `tools/oracle/context_oracle.py`. Rationale in `docs/SPECIFICATION.md` section 12.
- B2. Lexical weights ignore query terms that occur in no document. Affected: `src/relevance.rs`.
- D1. The per-task token-reduction value is absent when the full-context count is zero, instead of dividing by zero. Affected: `src/evaluation.rs`.
- L1. The server counter's parameter string includes `scope=isolated_segment`. Affected: `src/measurement.rs`.

### Not changed

- Compared with the M01 archive (`evidence/baseline_m01_sha256.txt`, `evidence/baseline_comparison.txt`): 20 files are byte-identical, 5 changed (`.gitignore` and the four Rust sources listed above), none were removed, and the rest are new.
- No dependency was added or changed. `Cargo.lock` is not present because it cannot be generated without network access.

### Found during review, not changed

- `measurement.rs`: `ServerCounter` reports counts of isolated segments as `exact`. Receipts report the total as approximate because framing is assumed. Retained as designed; see the taxonomy in the specification.
- `audit.rs`: the budget recount uses the pipeline's own metering code, so it checks consistency, not the charging formula. Independent verification of charges is performed by the oracle.
