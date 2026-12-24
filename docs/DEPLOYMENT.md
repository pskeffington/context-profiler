# Deployment plan

Status: PROPOSED. No Linux, Kubernetes or Raspberry Pi deployment is established by the macOS qualification record.

## Linux first

Close M01 including archive verification. On the Linux station, check architecture, Rust/Cargo, C compiler, Python and Node. Run the native qualification runner with the committed lockfile. Discover existing Kubernetes services, namespaces, model identity, tokenizer API and network policies without modifying them.

```sh
cargo build --release --locked
bash tools/qualify/run_native_gates.sh
kubectl get nodes -o wide
kubectl get svc,deploy -A
```

Use the existing CLI or Rust library for the first live text-only tokenizer qualification. Validate model identity, context capacity, rendered template counts and failure behavior. Never truncate mandatory content. Do not claim rendered counts from isolated segments.

## Proposed service

After baseline acceptance, implement an HTTP wrapper with /healthz, /readyz, /v1/profile and /metrics. These endpoints do not exist in the current implementation. Validate versioned requests, bound payloads, concurrency and timeouts, and return typed blocked/error outcomes. Authenticate callers and restrict inference endpoint configuration to approved destinations.

Build a pinned multi-stage image, run non-root with read-only root filesystem and restricted network access. Start with one internal ClusterIP replica, CPU request 250m/limit 1, memory request 128Mi/limit 512Mi, no GPU. These are provisional settings, not measured requirements. Mount writable storage only where required. Do not expose externally.

## Integration and rollback

Resolve model/template identity before budgeting. Enable the router adapter behind a disabled-by-default feature flag. Unsupported modalities bypass profiling only through an independently safe existing path. A mandatory-budget failure must never silently bypass the gate. Compare identical baseline/profiled tasks with fixed model and decoding configuration. Record token counts, profiling overhead, TTFT, throughput, latency, errors and constraint retention. Require quality evaluation before policy promotion.

Disable the feature flag and restore the prior route on regression. Preserve receipts and evidence. Do not change production routing without authorization.

## Raspberry Pi

After Linux qualification, build and test on ARM64 Linux. Measure CPU, memory and network overhead to the GPU station before deciding placement. No Pi deployment is assumed.

Record source SHA, image digest, model identity, commands, exit codes and logs in evidence/deployment/ when executed. See [machine-readable plan](deployment-plan.json).
