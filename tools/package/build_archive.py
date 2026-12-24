import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

WORKING = Path("/home/claude/cp-m012")
ROOT_NAME = "context-profiler-m01.2-dev"
ARCHIVE_NAME = ROOT_NAME + ".zip"
OUTPUT = Path("/mnt/user-data/outputs") / ARCHIVE_NAME
SUMMARY = Path("/home/claude/work/packaging_summary.json")
FIXED_TIME = (2026, 12, 24, 0, 0, 0)
GENERATED = "SHA256SUMS"
EXCLUDED_NAMES = frozenset({
    ".DS_Store", "Thumbs.db", "desktop.ini", "__MACOSX", "__pycache__",
    ".pytest_cache", ".git", ".idea", ".vscode", "target",
})
EXCLUDED_SUFFIXES = frozenset({
    ".pyc", ".pyo", ".sqlite", ".sqlite-journal", ".sqlite-shm", ".sqlite-wal",
    ".zip", ".swp", ".tmp",
})


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_excluded(relative):
    if any(part in EXCLUDED_NAMES or part.startswith("._") for part in relative.parts):
        return True
    return relative.suffix in EXCLUDED_SUFFIXES


def collect(root):
    names = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = PurePosixPath(path.relative_to(root).as_posix())
        if is_excluded(relative) or relative.name == GENERATED:
            continue
        names.append(relative.as_posix())
    return sorted(names)


def inventory(names, root=WORKING):
    def count(predicate):
        return sum(1 for name in names if predicate(name))
    return {
        "rust_source_files": count(lambda n: n.startswith("src/") and n.endswith(".rs")),
        "rust_test_files": count(lambda n: n.startswith("tests/") and n.endswith(".rs")),
        "sqlite_migrations": count(lambda n: n.startswith("migrations/") and n.endswith(".sql")),
        "json_schemas": count(lambda n: n.startswith("contracts/") and n.endswith(".schema.json")),
        "request_fixtures": count(lambda n: n.startswith("fixtures/requests/") and n.endswith(".json")),
        "task_fixtures": count(lambda n: n.startswith("fixtures/tasks/") and n.endswith(".json")),
        "oracle_expectations": count(lambda n: n.startswith("fixtures/expected/") and n.endswith(".json")),
        "tokenizer_fixture_files": count(lambda n: n.startswith("fixtures/tokenizer/")),
        "rust_test_functions": sum((root / n).read_text(encoding="utf-8").count("#[test]") for n in names if n.startswith("tests/") and n.endswith(".rs")),
        "python_tool_files": count(lambda n: n.startswith("tools/") and n.endswith(".py")),
        "shell_runner_scripts": count(lambda n: n.startswith("tools/") and n.endswith(".sh")),
    }


def stage(names, staging):
    for name in names:
        target = staging / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(WORKING / name, target)
    leftovers = [
        path for path in staging.rglob("*")
        if path.is_file() and is_excluded(PurePosixPath(path.relative_to(staging).as_posix()))
    ]
    if leftovers:
        raise SystemExit(f"excluded entries reached staging: {leftovers}")


def write_sums(staging, names):
    lines = [f"{sha256_of(staging / name)}  {name}" for name in names]
    (staging / GENERATED).write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_zip(staging, all_names, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.unlink(missing_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in all_names:
            info = zipfile.ZipInfo(f"{ROOT_NAME}/{name}", date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, (staging / name).read_bytes())


def verify(all_names, staging, destination):
    checks = {}
    with zipfile.ZipFile(destination) as archive:
        checks["archive_test_clean"] = archive.testzip() is None
        members = sorted(info.filename for info in archive.infolist() if not info.is_dir())
    checks["members_match_manifest"] = members == sorted(f"{ROOT_NAME}/{name}" for name in all_names)
    checks["no_excluded_members"] = not any(
        is_excluded(PurePosixPath(member[len(ROOT_NAME) + 1:])) for member in members
    )
    with tempfile.TemporaryDirectory() as temporary:
        with zipfile.ZipFile(destination) as archive:
            archive.extractall(temporary)
        top_level = sorted(path.name for path in Path(temporary).iterdir())
        extracted = Path(temporary) / ROOT_NAME
        checks["single_root_directory"] = top_level == [ROOT_NAME]
        found = collect(extracted)
        checks["extracted_files_match_manifest"] = sorted(found + [GENERATED]) == all_names
        sums = {}
        for line in (extracted / GENERATED).read_text(encoding="utf-8").splitlines():
            digest, name = line.split("  ", 1)
            sums[name] = digest
        checks["sha256sums_cover_every_file_but_itself"] = sorted(sums) == found
        checks["checksums_match_extracted_bytes"] = all(
            sha256_of(extracted / name) == digest for name, digest in sums.items()
        )
        checks["extracted_bytes_equal_staged_bytes"] = all(
            (extracted / name).read_bytes() == (staging / name).read_bytes() for name in all_names
        )
        checkpoint = json.loads((extracted / "CHECKPOINT.json").read_text(encoding="utf-8"))
        checks["checkpoint_status_unverified"] = checkpoint["status"] == "IMPLEMENTED_UNVERIFIED"
        checks["checkpoint_inventory_matches_tree"] = checkpoint["inventory"] == inventory(found, extracted)
    return checks


def main():
    names = collect(WORKING)
    expected = json.loads((WORKING / "CHECKPOINT.json").read_text(encoding="utf-8"))
    if inventory(names, WORKING) != expected["inventory"]:
        raise SystemExit(f"inventory mismatch: {inventory(names, WORKING)} != {expected['inventory']}")
    with tempfile.TemporaryDirectory() as temporary:
        staging = Path(temporary) / ROOT_NAME
        stage(names, staging)
        write_sums(staging, names)
        all_names = sorted(names + [GENERATED])
        build_zip(staging, all_names, OUTPUT)
        checks = verify(all_names, staging, OUTPUT)
    summary = {
        "archive": str(OUTPUT),
        "archive_sha256": sha256_of(OUTPUT),
        "archive_bytes": OUTPUT.stat().st_size,
        "file_entries": len(all_names),
        "checksum_entries": len(all_names) - 1,
        "checks": checks,
        "all_checks_passed": all(checks.values()),
        "inventory": inventory(names, WORKING),
    }
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if not summary["all_checks_passed"]:
        raise SystemExit("verification failed")


if __name__ == "__main__":
    main()
