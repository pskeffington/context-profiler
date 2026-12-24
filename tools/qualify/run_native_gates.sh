#!/usr/bin/env bash
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
EVIDENCE="$ROOT/evidence/native"
SUMMARY="$EVIDENCE/summary.tsv"
mkdir -p "$EVIDENCE"
: > "$SUMMARY"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
BIN="$ROOT/target/debug/context-profiler"

record() {
  printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" >> "$SUMMARY"
}

step() {
  local gate="$1" name="$2" log="$3"
  shift 3
  (cd "$ROOT" && "$@") > "$log" 2>&1
  local code=$?
  if [ "$code" -eq 0 ]; then record "$gate" "$name" PASS "$log"; else record "$gate" "$name" "FAIL($code)" "$log"; fi
}

if ! command -v cargo >/dev/null 2>&1; then
  record G01 toolchain BLOCKED "cargo is not on PATH"
  cat "$SUMMARY"
  exit 2
fi

{
  rustc --version
  cargo --version
  cargo clippy --version || echo "clippy: not installed"
  rustfmt --version || echo "rustfmt: not installed"
} > "$EVIDENCE/toolchain.txt" 2>&1
record G01 toolchain-recorded PASS "$EVIDENCE/toolchain.txt"

if [ ! -f "$ROOT/Cargo.lock" ]; then
  step G01 generate-lockfile "$EVIDENCE/lockfile.log" cargo generate-lockfile
fi
if [ -f "$ROOT/Cargo.lock" ]; then
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$ROOT/Cargo.lock" > "$EVIDENCE/cargo_lock.sha256"
  else
    shasum -a 256 "$ROOT/Cargo.lock" > "$EVIDENCE/cargo_lock.sha256"
  fi
  if [ ! -s "$EVIDENCE/cargo_lock.sha256" ]; then
    record G01 cargo-lock-hash FAIL "$EVIDENCE/cargo_lock.sha256"
  fi
  record G01 cargo-lock-present PASS "$EVIDENCE/cargo_lock.sha256"
else
  record G01 cargo-lock-present FAIL "$EVIDENCE/lockfile.log"
fi

cp -r "$ROOT/src" "$ROOT/tests" "$WORK/"
step G02 fmt-apply "$EVIDENCE/fmt_apply.log" cargo fmt --all
diff -ru "$WORK/src" "$ROOT/src" > "$EVIDENCE/fmt_changes.diff"
diff -ru "$WORK/tests" "$ROOT/tests" >> "$EVIDENCE/fmt_changes.diff"
step G02 fmt-check "$EVIDENCE/fmt_check.log" cargo fmt --all -- --check
step G02 clippy-strict "$EVIDENCE/clippy.log" cargo clippy --all-targets --locked -- -D warnings
step G01 build-debug "$EVIDENCE/build_debug.log" cargo build --locked
step G01 build-release "$EVIDENCE/build_release.log" cargo build --release --locked
step G03 test-suite "$EVIDENCE/test.log" cargo test --all-targets --locked
awk '/^test result/ {p += $4; f += $6} END {print p " passed, " f " failed"}' "$EVIDENCE/test.log" > "$EVIDENCE/test_totals.txt"
if grep -q ' 0 failed' "$EVIDENCE/test_totals.txt" && ! grep -q '^0 passed' "$EVIDENCE/test_totals.txt"; then
  record G03 test-totals PASS "$EVIDENCE/test_totals.txt"
else
  record G03 test-totals FAIL "$EVIDENCE/test_totals.txt"
fi

step G04 migrate-first "$EVIDENCE/migrate_first.log" "$BIN" migrate --database "$WORK/experiments.sqlite"
step G04 migrate-second "$EVIDENCE/migrate_second.log" "$BIN" migrate --database "$WORK/experiments.sqlite"
if [ "$(tr -d '[:space:]' < "$EVIDENCE/migrate_second.log")" = "2" ]; then
  record G04 schema-version-2 PASS "$EVIDENCE/migrate_second.log"
else
  record G04 schema-version-2 FAIL "$EVIDENCE/migrate_second.log"
fi

MANIFEST="$ROOT/fixtures/manifest.json"
if ! NAMES="$(python3 -B -c "import json,sys; print(' '.join(json.load(open(sys.argv[1]))['valid']))" "$MANIFEST")" || [ -z "$NAMES" ]; then
  record G05 fixture-manifest FAIL "$MANIFEST"
  cat "$SUMMARY"
  exit 1
fi
: > "$EVIDENCE/profile_exit_codes.tsv"
DETERMINISTIC=1
for name in $NAMES; do
  extra=()
  if [ "$name" = "prefix_reuse" ]; then
    (cd "$ROOT" && "$BIN" profile --request fixtures/requests/prefix_reuse_previous.json > "$WORK/previous.json" 2>>"$EVIDENCE/profile_stderr.log")
    extra=(--previous-receipt "$WORK/previous.json")
  fi
  (cd "$ROOT" && "$BIN" profile --request "fixtures/requests/$name.json" ${extra[@]+"${extra[@]}"} > "$WORK/$name.a.json" 2>>"$EVIDENCE/profile_stderr.log"); first=$?
  (cd "$ROOT" && "$BIN" profile --request "fixtures/requests/$name.json" ${extra[@]+"${extra[@]}"} > "$WORK/$name.b.json" 2>>"$EVIDENCE/profile_stderr.log"); second=$?
  printf '%s\t%s\t%s\n' "$name" "$first" "$second" >> "$EVIDENCE/profile_exit_codes.tsv"
  if [ "$first" -ne "$second" ] || { [ "$first" -ne 0 ] && [ "$first" -ne 3 ]; } || ! cmp -s "$WORK/$name.a.json" "$WORK/$name.b.json"; then
    DETERMINISTIC=0
    echo "nondeterministic: $name" >> "$EVIDENCE/determinism.log"
  fi
done
if [ "$DETERMINISTIC" -eq 1 ]; then
  record G05 profile-repeat-identical PASS "$EVIDENCE/profile_exit_codes.tsv"
else
  record G05 profile-repeat-identical FAIL "$EVIDENCE/determinism.log"
fi
if grep -q '"rendered_context_tokens"' "$WORK/basic_profile.a.json"; then
  record G09 unmeasured-rendered-context PASS "$EVIDENCE/sample_receipt_basic_profile.json"
else
  record G09 unmeasured-rendered-context FAIL "$EVIDENCE/sample_receipt_basic_profile.json"
fi
cp "$WORK/basic_profile.a.json" "$EVIDENCE/sample_receipt_basic_profile.json"

step G05 compare-first "$EVIDENCE/compare_first.log" "$BIN" compare --tasks fixtures/tasks --database "$WORK/compare.sqlite" --experiment m01
step G05 compare-second "$EVIDENCE/compare_second.log" "$BIN" compare --tasks fixtures/tasks --database "$WORK/compare.sqlite" --experiment m01
if grep -q '"reproduced":true' "$EVIDENCE/compare_second.log"; then
  record G05 compare-reproduced PASS "$EVIDENCE/compare_second.log"
else
  record G05 compare-reproduced FAIL "$EVIDENCE/compare_second.log"
fi

step G04 sqlite-migrations "$EVIDENCE/py_sqlite_migrations.log" env PYTHONDONTWRITEBYTECODE=1 python3 tools/validate/sqlite_migration_check.py
step G04 sqlite-persistence "$EVIDENCE/py_sqlite_persistence.log" env PYTHONDONTWRITEBYTECODE=1 python3 tools/validate/sqlite_persistence_check.py
step G08 tokenizer-conformance "$EVIDENCE/py_tokenizer.log" env PYTHONDONTWRITEBYTECODE=1 python3 tools/validate/tokenizer_conformance.py
step G05 regeneration-determinism "$EVIDENCE/py_determinism.log" env PYTHONDONTWRITEBYTECODE=1 python3 tools/validate/determinism_check.py
step G06 oracle-suite "$EVIDENCE/py_oracle.log" sh -c 'cd tools/oracle && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s . -p "test_*.py" -v'
if [ -z "${AJV_NODE_PATH:-}" ] && command -v npm >/dev/null 2>&1; then
  AJV_NODE_PATH="$(npm root -g)"
fi
if command -v node >/dev/null 2>&1 && NODE_PATH="${AJV_NODE_PATH:-}" node -e 'require("ajv")' >/dev/null 2>&1; then
  step G08 contract-validation "$EVIDENCE/py_contracts.log" env NODE_PATH="$AJV_NODE_PATH" node tools/validate/validate_contracts.js
else
  record G08 contract-validation BLOCKED "set AJV_NODE_PATH to the ajv installation"
fi

FAILURES="$(awk -F'\t' '$3 ~ /^FAIL/ || $3 == "BLOCKED" || $3 == "SKIPPED" {n++} END {print n + 0}' "$SUMMARY")"
cat "$SUMMARY"
if [ "$FAILURES" -eq 0 ]; then exit 0; fi
exit 1
