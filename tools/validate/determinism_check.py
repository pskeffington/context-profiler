import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GENERATORS = ["tools/fixtures/build_fixtures.py", "tools/oracle/regenerate_expected.py", "tools/contracts/build_schemas.py"]


def snapshot(base):
    files = {}
    for sub in ("fixtures", "contracts"):
        for path in sorted((base / sub).rglob("*")):
            if path.is_file():
                files[path.relative_to(base).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def regenerate(label):
    temp = Path(tempfile.mkdtemp(prefix=f"m012-{label}-"))
    try:
        for sub in ("tools", "fixtures", "contracts", "migrations"):
            shutil.copytree(ROOT / sub, temp / sub, ignore=shutil.ignore_patterns("__pycache__"))
        for generator in GENERATORS:
            subprocess.run([sys.executable, "-B", generator], cwd=temp, check=True, stdout=subprocess.DEVNULL)
        return snapshot(temp)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def differences(left, right):
    keys = set(left) | set(right)
    return sorted(k for k in keys if left.get(k) != right.get(k))


baseline = snapshot(ROOT)
first = regenerate("first")
second = regenerate("second")
vs_baseline = differences(baseline, first)
between_runs = differences(first, second)
report = {
    "files_snapshotted": len(baseline),
    "generators": GENERATORS,
    "regeneration_matches_committed_baseline": not vs_baseline,
    "differences_vs_baseline": vs_baseline,
    "two_regenerations_identical": not between_runs,
    "differences_between_runs": between_runs,
}
print(json.dumps(report, indent=2))
sys.exit(0 if not vs_baseline and not between_runs else 1)
