# Architecture

The component diagram is `docs/architecture.svg`, generated from `docs/architecture.dot` with Graphviz 2.43.0.

Components, in data-flow order:

1. Ingestion (`src/ingestion.rs`) validates the request envelope and each item, classifies items into kinds and trust levels, verifies file content hashes, and resolves the current turn. It rejects invalid input before any measurement.
2. Units (`src/compaction.rs`, `build_units`) group items by turn and kind and order the groups.
3. Measurement (`src/measurement.rs`) counts tokens through a heuristic counter or a server adapter. The adapters are llama.cpp and vLLM `/tokenize`; each checks that the requested model is served before counting.
4. Compaction (`src/compaction.rs`) excludes obsolete superseded units and duplicate units, and assigns each source to a carrier unit.
5. Relevance (`src/relevance.rs`) computes lexical relevance or uses supplied scores, recency, and utility.
6. Budget (`src/budget.rs`) forces mandatory units and their carriers, selects optional units greedily by density or relevance, and reports the fractional upper bound and the gap.
7. Assembly (`src/assembly.rs`) renders evidence in an untrusted envelope and emits messages and citations.
8. Prefix (`src/prefix.rs`) hashes admitted messages into a chain and measures reuse against a previous receipt.
9. Audit (`src/audit.rs`) recounts tokens through the same metering code and checks retention, roles, content, order, trust, citations, and budget.
10. Receipt and context contracts (`src/contract/`) are the serialized outputs.
11. Storage (`src/storage.rs`, `migrations/`) records experiments, runs, per-strategy receipts, metrics with their exactness, and failures.
12. Evaluation (`src/evaluation.rs`) runs both strategies over tasks and produces a comparison report with an acceptance result.

The independent oracle (`tools/oracle/`) implements the specification in `docs/SPECIFICATION.md` without reading the Rust code, and produces the expectations that the Rust tests compare against.

The CLI (`src/main.rs`) exposes `profile`, `compare`, and `migrate`. Exit codes are documented in `BUILD.md`.
