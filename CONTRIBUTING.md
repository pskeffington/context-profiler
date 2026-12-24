# Contributing

Read [AGENTS.md](AGENTS.md), [SPECIFICATION.md](docs/SPECIFICATION.md) and [ROADMAP.md](ROADMAP.md) before changing behavior. Use a scoped branch and submit a reviewable change with source revision, rationale, tests and evidence. Preserve existing contracts and unrelated behavior.

## Verification

Install Rust, a C compiler, Python 3 and Node.js. Use the committed Cargo.lock.

```sh
npm install --global ajv@6.15.0
bash tools/qualify/run_native_gates.sh
```

The runner applies formatting. Review its diff and record the exit status and evidence in docs/VALIDATION.md. Never suppress failing gates. Regenerate fixtures through the generators rather than editing expected outputs. Behavior changes require specification, oracle, tests and changelog updates. Required-field changes require a new schema version. SQL migrations are append-only.

Do not commit credentials, private prompts, build output or OS metadata. Review evidence for sensitive content. Report security issues privately to the repository maintainer. Deployment and promotion require separate authorization. See [deployment plan](docs/DEPLOYMENT.md).
