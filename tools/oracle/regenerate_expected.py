import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import context_oracle as oracle

FIXTURES = HERE.parents[1] / "fixtures"
PREVIOUS_FIXTURES = {"prefix_reuse": "prefix_reuse_previous"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def summarize(record):
    if record["result"] == "rejected":
        return record["rejection"]["code"]
    profiled = record["strategies"]["profiled"]
    full = record["strategies"]["full_context"]
    retained = sum(1 for entry in profiled["items"] if entry["decision"] == "retained")
    return f"profiled={profiled['outcome']} retained={retained} full={full['outcome']}"


def main():
    manifest = load(FIXTURES / "manifest.json")
    expected_dir = FIXTURES / "expected"
    for name in manifest["valid"]:
        request = load(FIXTURES / "requests" / f"{name}.json")
        previous_name = PREVIOUS_FIXTURES.get(name)
        previous = load(FIXTURES / "requests" / f"{previous_name}.json") if previous_name else None
        record = oracle.qualification_record(name, request, previous)
        if record["result"] != "normalized":
            raise SystemExit(f"{name}: rejected {record['rejection']}")
        dump(expected_dir / f"{name}.json", record)
        print(f"valid    {name:24s} {summarize(record)}")
    failures = []
    for name, intent in sorted(manifest["invalid"].items()):
        request = load(FIXTURES / "requests" / f"{name}.json")
        record = oracle.qualification_record(name, request)
        observed = record.get("rejection")
        if record["result"] != "rejected" or observed != {"layer": intent["layer"], "code": intent["code"], "item_id": intent["item_id"]}:
            failures.append((name, intent, observed or summarize(record)))
        dump(expected_dir / f"{name}.json", record)
        print(f"invalid  {name:32s} {summarize(record)}")
    if failures:
        raise SystemExit(f"intent mismatches: {failures}")
    print(json.dumps({"valid": len(manifest["valid"]), "invalid": len(manifest["invalid"]), "intent_mismatches": 0}))


if __name__ == "__main__":
    main()
