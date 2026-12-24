# Integration boundaries

Status: boundaries are defined from the profiler side only. No interface specification was provided for the external systems below, so every external contract is marked for confirmation by its owner. Live integration is deferred until baseline acceptance (M01.1 gates G01 to G10).

## Principles

The profiler is an independently testable component. It accepts and emits versioned JSON contracts and exposes a Rust library API and a command-line interface. It does not read or write any external system directly. Failures are reported as typed errors and non-zero exit codes; a blocked outcome (exit 3) means that mandatory context does not fit and must not be truncated by the caller.

## Contracts crossing each boundary

| Contract | Direction | Schema |
|---|---|---|
| Request | into the profiler | `contracts/context_profiler.request.v1.schema.json` |
| Receipt | out of the profiler | `contracts/context_profiler.receipt.v1.schema.json` |
| Assembled context | out of the profiler | `contracts/context_profiler.context.v1.schema.json` |
| Task | into the comparison harness | `contracts/context_profiler.task.v1.schema.json` |
| Comparison report | out of the comparison harness | `contracts/context_profiler.comparison.v1.schema.json` |
| Experiment record | to the registry | SQLite schema in `migrations/` |

## Boundary: AQC

Role in the profiler: source of candidate items. Expected producer obligations: assign stable item identifiers, state the kind, role, and origin of each item, and mark items whose omission is unacceptable as mandatory. Profiler obligations: report any dropped or blocked item in the receipt, with a reason.

Open questions for the owner: the meaning of AQC's item identifiers across runs; whether AQC supplies relevance scores (`relevance_ppm`) and on what scale; how AQC's constraints map to the `mandatory` flag.

## Boundary: Adaptive Harness

Role in the profiler: supplies tasks and consumes comparison reports to decide configurations. Profiler obligations: comparison reports state the evidence class (`simulated` or `live_inference`) and list unmeasured metrics, so the harness can distinguish them.

Open questions: how tasks are generated; whether the harness needs per-task receipts as well as the summary; how it selects the counter (heuristic, llama.cpp, or vLLM adapter).

## Boundary: AegisMesh

Role in the profiler: AegisMesh is the user's locally controlled infrastructure and multi-agent orchestration project, implemented in Rust. Two integration paths are possible: link the `context_profiler` library crate, or invoke the CLI and exchange JSON files. The profiler does not require a network service.

Open questions: which path is intended; how agent handoffs and tool schemas are represented as profiler items (kind `tool_schema` or `conversation`); whether AegisMesh needs a streaming interface.

## Boundary: Multimodal Router

Role in the profiler: none in M01.1. The profiler handles text only. Items with non-text content are not representable; the content variants are `inline` text and `file` with a SHA-256 check.

Required before integration: a content variant for each modality; a token-measurement path for each modality (the current counters measure text only); and an agreed rule for how a router-supplied relevance score is converted to `relevance_ppm`.

## Boundary: AIO-04 Experiment Registry

Role in the profiler: the registry is the proposed destination for experiment records. The SQLite schema in `migrations/` stores experiments (name and version, keyed by a specification digest), runs, per-strategy receipts, metrics with their exactness status, and failures.

Open questions: whether AIO-04 is a separate service or the same database file; the registry's identifier and versioning scheme, which the profiler's `(name, version)` key must match; and whether AIO-04 requires the full comparison report, the summary only, or both.

## Compatibility rules

A change to any contract's required fields is a new schema version. The profiler's `schema` field identifies the version, and consumers must reject unknown versions. Migrations are append-only: a changed migration fails its recorded checksum. New counters must report the exactness and scope of their counts.

## Deployment sequencing

The initial integration is text-only through the existing library or CLI. Resolve target model and template before budgeting. A proposed HTTP wrapper and router feature flag are specified in [DEPLOYMENT.md](DEPLOYMENT.md). External contracts remain unconfirmed. Non-text payloads are not supported by the current profiler. AIO-04 retains promotion authority; Automation Supervisor coordinates durable execution, not context selection. Inference Profiler and Evaluation Engine are proposed consumers of correlated performance and quality evidence.
