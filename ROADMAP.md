# Roadmap

Current position: M01.3 native evidence recorded; M01.4 closeout pending. M02 remains gated on M01 acceptance. See docs/deployment-plan.json.

| Milestone | Scope | Gate summary | Status |
|---|---|---|---|
| M01 | Rust crate, migrations, CLI, first archive | Implementation without compilation | Delivered as `IMPLEMENTED_UNVERIFIED` |
| M01.1 | Oracle, fixtures, schemas, specification, packaging | G01 to G10 | Delivered as `IMPLEMENTED_UNVERIFIED`; G01 to G03 blocked |
| M01.2 | Labelling corrections (D2, U1), lexical import check, SQLite and tokenizer conformance, determinism, native runner | G01 to G10 | Delivered as `IMPLEMENTED_UNVERIFIED`; G01 to G03 blocked; G04, G05, G08, G09 partial |
| M01 qualification | Native compilation, tests, oracle-to-Rust comparison, Cargo.lock | G01 to G10 pass | Native evidence recorded; archive and gate reconciliation pending |
| M02 | Live tokenizer validation against llama.cpp and vLLM servers; rendered-context measurement; template framing measurement | Server responses recorded; rendered counts compared with segment sums | Not started; gated on M01 qualification |
| M03 | Template framing overhead and multi-message folding policy | Framing measured per model; receipts report framing as measured | Not started |
| M04 | Exact search for small instances; margin calibration | Empirical margin derived from M02 data with stated confidence | Not started |
| M05 | Integration adapters for AQC, Adaptive Harness, AegisMesh, Multimodal Router, AIO-04 | Interface specifications confirmed by each owner | Not started; blocked on owner specifications |
| M06 | Answer-quality evaluation, observed cache hits, inference latency | Measured metrics replace the not-measured entries | Not started; requires inference access |

Current blocking dependency: reconcile the recorded native evidence and verify the M01.3 archive. Linux and live tokenizer qualification follow closeout.


## M01.3 remediation (pending native rerun)

The reported macOS run built debug and release and passed 25 Rust tests, but strict Clippy and Python dispatch failed. These are historical user-reported results, not acceptance evidence for this revision. The checked division lint and shifted gate arguments are corrected. The runner now supports macOS checksum tooling, detects missing fixture enumeration, preserves argument boundaries, and treats unavailable AJV as blocking. Run the full runner again; M02 remains gated.

## Deployment sequencing

See [deployment plan](docs/DEPLOYMENT.md). Linux first, ARM64 Pi assessment after qualification. Existing M02–M06 scope and dependencies remain authoritative.
