# Build instructions

Status: `IMPLEMENTED_UNVERIFIED`. No Rust toolchain has compiled this source. See `CHECKPOINT.json`.

## Requirements

- Rust and Cargo. The manifest and standard-library calls imply 1.74 or newer; this is untested, and dependencies may need a newer toolchain.
- A C compiler, because `rusqlite` builds its bundled SQLite.
- crates.io access or vendored crates for the first build. `Cargo.lock` is not included; commit the one Cargo generates.

| Crate | Requirement | Features | Default features |
|---|---|---|---|
| `clap` | `4.5` | derive | yes |
| `rusqlite` | `0.37` | bundled | yes |
| `serde` | `1.0` | derive | yes |
| `serde_json` | `1.0` |  | yes |
| `sha2` | `0.10` |  | yes |
| `thiserror` | `2.0` |  | yes |
| `ureq` | `3.0` | json | no |

## Commands

```sh
sha256sum -c SHA256SUMS
cargo build
cargo clippy --all-targets
cargo run -- migrate --database experiments.sqlite
cargo run -- profile --request request.json --context-out context.json
cargo run -- compare --tasks tasks --database experiments.sqlite --experiment m01
```

`request.json` and the `tasks` directory are inputs you supply; no fixtures are included. `cargo test` currently runs zero tests.

Exit codes: `0` success, `1` error, `2` invalid arguments, `3` mandatory context exceeds capacity, `4` comparison rejected.

## Python tools

Python 3 standard library only. This checks syntax and nothing else, and it treats Rust comments as errors:

```sh
python3 tools/rustcheck/rparser.py $(find src -name '*.rs')
```

`tools/rustcheck/rcheck.py` is unfinished, has no entry point and has never been run on this crate.
