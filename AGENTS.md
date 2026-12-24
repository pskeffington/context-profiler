# Agent instructions for this repository

These rules apply to any automated coding agent working in this repository.

1. Do not state that code compiles, that tests pass, or that a gate is satisfied unless you ran the command and recorded its exit code and output in `docs/VALIDATION.md`. Syntax checks and reading the code are not compilation.
2. Write no comments, docstrings, or decorative headers in source code or tests. Documentation belongs in `docs/`, `README.md`, or `BUILD.md`.
3. Do not edit `fixtures/expected/` by hand. Change the generator (`tools/fixtures/build_fixtures.py`) or the oracle (`tools/oracle/context_oracle.py`), then run `tools/oracle/regenerate_expected.py`.
4. Keep the oracle independent of the Rust code. Do not derive oracle results from Rust output.
5. A behavior change must update `docs/SPECIFICATION.md`, `docs/CHANGELOG.md`, the oracle, and the tests together.
6. Do not add dependencies without recording the reason, the version, and the feature set in `BUILD.md`.
7. Do not commit or package operating-system metadata, caches, build output, or secrets. The archive builder rejects them.
8. Do not begin a later milestone until the acceptance gates of the current one are satisfied or explicitly reported as blocked.
9. Preserve existing component boundaries: ingestion, measurement, relevance, budget, compaction, assembly, prefix, audit, storage, and evaluation remain separate modules.
10. When a check cannot run in the environment, record it as blocked with the reason, rather than omitting it.
11. Native gate results come only from `tools/qualify/run_native_gates.sh` output in `evidence/native/`. Do not record a native result from any other source.
12. A static or lexical check is not a compilation. Label it as such wherever it is reported.

13. Follow `docs/deployment-plan.json` for proposed deployment sequencing. Confirm live interfaces before implementation. Do not bypass mandatory-budget rejection or enable production routing without authorization.
14. Keep `llms.txt` and `CONTRIBUTING.md` aligned with canonical contracts and evidence.
