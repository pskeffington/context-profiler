# Roadmap

Current position: M01.1, qualification of the M01 implementation. M02 has not begun and must not begin until the M01.1 acceptance gates in `CHECKPOINT.json` are satisfied or explicitly reported as blocked by the owner.

| Milestone | Scope | Gate summary | Status |
|---|---|---|---|
| M01 | Rust crate, migrations, CLI, first archive | Implementation without compilation | Delivered as `IMPLEMENTED_UNVERIFIED` |
| M01.1 | Native compilation, tests, independent oracle, schemas, specification, packaging | G01 to G10 | In progress; G01 to G03 blocked by missing toolchain and network access |
| M02 | Live tokenizer validation against llama.cpp and vLLM servers, including server-rendered prompt counts and template framing measurement | Adapter responses recorded from real servers; rendered counts compared with segment sums | Not started |
| M03 | Measurement of chat-template framing overhead and multi-message folding policy | Framing measured per model; receipts report framing as measured | Not started |
| M04 | Selection beyond greedy for small instances (exact search with bounds) and calibration of the approximation margin | Empirical margin derived from M02 data with stated confidence | Not started |
| M05 | Integration adapters for AQC, Adaptive Harness, AegisMesh, Multimodal Router and AIO-04 | Interface specifications confirmed by each owner | Not started; blocked on owner specifications |
| M06 | Answer-quality evaluation with a model, observed cache hits, and inference latency | Measured metrics replace the current not-measured entries | Not started; requires inference access |

Dependencies: M02 requires access to a llama.cpp server and a vLLM server, or recorded responses from them. M05 requires owner specifications. M06 requires model inference and cache telemetry.
