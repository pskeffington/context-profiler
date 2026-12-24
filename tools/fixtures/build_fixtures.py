import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"

SYS = "system_instruction"
TOOL = "tool_schema"
CONV = "conversation"
EVID = "evidence"
CUR = "current_request"
REQUEST_SCHEMA = "context_profiler.request.v1"
TASK_SCHEMA = "context_profiler.task.v1"
TOKENIZER_INPUT = "The quick brown fox jumps over the lazy dog."


def sized(seed, nbytes):
    unit = seed + " "
    return (unit * (nbytes // len(unit) + 2))[:nbytes]


def item(identifier, kind, role, origin, turn, text, **extra):
    provenance = {"origin": origin}
    if "source_id" in extra:
        provenance["source_id"] = extra.pop("source_id")
    record = {
        "id": identifier,
        "kind": kind,
        "role": role,
        "provenance": provenance,
        "turn": turn,
        "content": {"type": "inline", "text": text},
    }
    for key in ("mandatory", "relevance_ppm", "supersedes", "cites"):
        if key in extra:
            record[key] = extra[key]
    return record


def request(request_id, window, reserve, items, margin=0, minimum=0, half_life=4, ranking="density", schema=REQUEST_SCHEMA):
    return {
        "schema": schema,
        "request_id": request_id,
        "model": {
            "name": "fixture-model",
            "context_window_tokens": window,
            "framing": {"tokens_per_message": 2, "tokens_per_request": 3, "basis": "assumed"},
        },
        "output_reserve_tokens": reserve,
        "policy": {
            "ranking": ranking,
            "minimum_utility_ppm": minimum,
            "recency_half_life_turns": half_life,
            "approximation_margin_ppm": margin,
        },
        "items": items,
    }


DUPLICATE_TEXT = sized("Shared passage about the replicated index.", 120)
PREFIX_SYSTEM = sized("System: stable instructions.", 40)
PREFIX_TOOL = sized("Tool schema: search(query) returns ranked passages.", 120)
PREFIX_HISTORY = sized("Earlier question about the cache layout.", 60)

VALID = {
    "basic_profile": request("basic_profile", 200, 40, [
        item("sys", SYS, "system", "operator", 0, sized("System: answer carefully and cite sources.", 80)),
        item("tool-search", TOOL, "developer", "operator", 0, sized("Tool schema: search(query) returns ranked passages.", 120), relevance_ppm=300000),
        item("h1-user", CONV, "user", "user", 1, sized("Earlier question about the cache layout.", 60), relevance_ppm=200000),
        item("h1-assistant", CONV, "assistant", "model", 1, sized("Earlier answer describing the cache layout in detail.", 100), relevance_ppm=200000),
        item("ev-1", EVID, "tool", "retrieval", 2, sized("Passage A: cache latency metric measured per shard.", 200), source_id="doc-a", relevance_ppm=800000),
        item("ev-2", EVID, "tool", "retrieval", 2, sized("Passage B: unrelated release notes for the printer driver.", 240), source_id="doc-b", relevance_ppm=100000),
        item("current", CUR, "user", "user", 3, sized("Question: what is the cache latency metric?", 40)),
    ]),
    "margin_profile": request("margin_profile", 100, 20, [
        item("sys", SYS, "system", "operator", 0, sized("System: margin check.", 40)),
        item("ev-1", EVID, "tool", "retrieval", 1, sized("Evidence sample for margin arithmetic.", 40), source_id="doc-m", relevance_ppm=500000),
        item("current", CUR, "user", "user", 2, sized("Margin question?", 20)),
    ], margin=150000),
    "lexical_profile": request("lexical_profile", 300, 50, [
        item("sys", SYS, "system", "operator", 0, sized("System: answer from evidence.", 60)),
        item("ev-a", EVID, "tool", "retrieval", 1, "Cache latency metric results: the latency metric is stable for the cache tier.", source_id="doc-a"),
        item("ev-b", EVID, "tool", "retrieval", 1, "Unrelated printer driver notes and firmware changelog entries.", source_id="doc-b"),
        item("ev-c", EVID, "tool", "retrieval", 1, "Latency budgets for batch jobs.", source_id="doc-c"),
        item("current", CUR, "user", "user", 2, "What is the latency metric for the cache?"),
    ]),
    "duplicate_evidence": request("duplicate_evidence", 300, 50, [
        item("sys", SYS, "system", "operator", 0, sized("System: deduplicate evidence.", 40)),
        item("ev-1", EVID, "tool", "retrieval", 1, DUPLICATE_TEXT, source_id="doc-a"),
        item("ev-2", EVID, "tool", "retrieval", 1, DUPLICATE_TEXT, source_id="doc-b"),
        item("current", CUR, "user", "user", 2, sized("Which index is replicated?", 40)),
    ]),
    "superseded_history": request("superseded_history", 300, 50, [
        item("sys", SYS, "system", "operator", 0, sized("System: follow the latest instruction.", 40)),
        item("h1", CONV, "user", "user", 1, sized("Use metric alpha for reporting.", 60)),
        item("h2", CONV, "user", "user", 2, sized("Follow-up instruction: use metric beta instead.", 60), supersedes=["h1"]),
        item("h2a", CONV, "assistant", "model", 2, sized("Acknowledged: metric beta will be used.", 80)),
        item("ev-z", EVID, "tool", "retrieval", 2, sized("Supporting note on metric beta.", 100), source_id="doc-z", relevance_ppm=500000),
        item("current", CUR, "user", "user", 3, sized("Which metric should the report use?", 40)),
    ]),
    "cited_superseded": request("cited_superseded", 300, 50, [
        item("sys", SYS, "system", "operator", 0, sized("System: cite doc-old when relevant.", 60), cites=["doc-old"]),
        item("ev-old", EVID, "tool", "retrieval", 1, sized("Legacy passage that the system prompt cites.", 120), source_id="doc-old", relevance_ppm=0),
        item("ev-new", EVID, "tool", "retrieval", 2, sized("Replacement passage for the legacy document.", 120), source_id="doc-new", supersedes=["ev-old"], relevance_ppm=900000),
        item("current", CUR, "user", "user", 3, sized("Which passage applies?", 40)),
    ]),
    "blocked_mandatory": request("blocked_mandatory", 120, 10, [
        item("sys", SYS, "system", "operator", 0, sized("System: oversized mandatory instruction.", 400)),
        item("ev-1", EVID, "tool", "retrieval", 1, sized("Optional passage.", 80), source_id="doc-a", relevance_ppm=900000),
        item("current", CUR, "user", "user", 2, sized("Question?", 40)),
    ]),
    "exact_boundary": request("exact_boundary", 67, 40, [
        item("sys", SYS, "system", "operator", 0, sized("System: exact fit.", 40)),
        item("ev-1", EVID, "tool", "retrieval", 1, sized("Optional passage that cannot fit.", 40), source_id="doc-a", relevance_ppm=500000),
        item("current", CUR, "user", "user", 2, sized("Question: exact?", 40)),
    ]),
    "one_short_boundary": request("one_short_boundary", 66, 40, [
        item("sys", SYS, "system", "operator", 0, sized("System: exact fit.", 40)),
        item("ev-1", EVID, "tool", "retrieval", 1, sized("Optional passage that cannot fit.", 40), source_id="doc-a", relevance_ppm=500000),
        item("current", CUR, "user", "user", 2, sized("Question: exact?", 40)),
    ]),
    "zero_utility": request("zero_utility", 300, 50, [
        item("sys", SYS, "system", "operator", 0, sized("System: rank evidence.", 40)),
        item("ev-zero", EVID, "tool", "retrieval", 1, sized("Passage with zero relevance.", 40), source_id="doc-zero", relevance_ppm=0),
        item("ev-high", EVID, "tool", "retrieval", 1, sized("Passage with high relevance.", 40), source_id="doc-high", relevance_ppm=500000),
        item("current", CUR, "user", "user", 2, sized("Question: rank?", 40)),
    ]),
    "prefix_reuse_previous": request("prefix_reuse_previous", 300, 50, [
        item("sys", SYS, "system", "operator", 0, PREFIX_SYSTEM),
        item("tool-search", TOOL, "developer", "operator", 0, PREFIX_TOOL, relevance_ppm=300000),
        item("h1", CONV, "user", "user", 1, PREFIX_HISTORY),
        item("current", CUR, "user", "user", 2, sized("Previous question?", 40)),
    ]),
    "prefix_reuse": request("prefix_reuse", 300, 50, [
        item("sys", SYS, "system", "operator", 0, PREFIX_SYSTEM),
        item("tool-search", TOOL, "developer", "operator", 0, PREFIX_TOOL, relevance_ppm=300000),
        item("h1", CONV, "user", "user", 1, PREFIX_HISTORY),
        item("h2a", CONV, "assistant", "model", 2, sized("Assistant reply between turns.", 80)),
        item("current", CUR, "user", "user", 3, sized("Current question?", 40)),
    ]),
}


def base_invalid():
    return request("invalid_base", 200, 40, [
        item("sys", SYS, "system", "operator", 0, sized("System: answer carefully.", 60)),
        item("ev-1", EVID, "tool", "retrieval", 2, sized("Evidence passage for validation.", 100), source_id="doc-a", relevance_ppm=500000),
        item("current", CUR, "user", "user", 3, sized("Validation question?", 40)),
    ])


def find_item(req, identifier):
    for entry in req["items"]:
        if entry["id"] == identifier:
            return entry
    raise KeyError(identifier)


def m_schema(r): r["schema"] = "context_profiler.request.v0"
def m_request_id(r): r["request_id"] = "  "
def m_zero_reserve(r): r["output_reserve_tokens"] = 0
def m_no_capacity(r): r["output_reserve_tokens"] = 198
def m_margin(r): r["policy"]["approximation_margin_ppm"] = 2000000
def m_no_current(r): r["items"] = [e for e in r["items"] if e["kind"] != CUR]
def m_evidence_role(r): find_item(r, "ev-1")["role"] = "system"
def m_system_origin(r): find_item(r, "sys")["provenance"]["origin"] = "user"
def m_future_turn(r): r["items"].append(item("late", CONV, "user", "user", 5, sized("Late message.", 40)))
def m_unknown_citation(r): find_item(r, "sys")["cites"] = ["missing-doc"]
def m_empty_content(r): find_item(r, "ev-1")["content"]["text"] = "   "
def m_duplicate_id(r): r["items"].insert(2, item("ev-1", EVID, "tool", "retrieval", 2, sized("Second copy.", 60), source_id="doc-dup"))
def m_optional_instruction(r): find_item(r, "sys")["mandatory"] = False
def m_evidence_without_source(r): del find_item(r, "ev-1")["provenance"]["source_id"]
def m_supersede_forward(r):
    find_item(r, "ev-1")["supersedes"] = ["ev-2"]
    r["items"].insert(2, item("ev-2", EVID, "tool", "retrieval", 2, sized("Later passage.", 60), source_id="doc-b"))
def m_turn_order(r):
    r["items"] = [
        item("sys", SYS, "system", "operator", 0, sized("System: answer carefully.", 60)),
        item("c1", CONV, "user", "user", 2, sized("Second turn first.", 40)),
        item("c2", CONV, "user", "user", 1, sized("First turn later.", 40)),
        item("current", CUR, "user", "user", 3, sized("Validation question?", 40)),
    ]
def m_relevance_range(r): find_item(r, "ev-1")["relevance_ppm"] = 1000001
def m_unexpected_citation(r): find_item(r, "ev-1")["cites"] = ["doc-x"]
def m_unexpected_source(r): r["items"].insert(1, item("conv-src", CONV, "user", "user", 1, sized("Conversation with a source.", 40), source_id="doc-x"))


INVALID = [
    ("invalid_schema", m_schema, "request", None, "UnsupportedSchema"),
    ("invalid_empty_request_id", m_request_id, "request", None, "EmptyRequestId"),
    ("invalid_zero_reserve", m_zero_reserve, "request", None, "MissingOutputReserve"),
    ("invalid_no_capacity", m_no_capacity, "request", None, "NoInputCapacity"),
    ("invalid_policy_margin", m_margin, "request", None, "PolicyOutOfRange"),
    ("invalid_no_current_request", m_no_current, "request", None, "MissingCurrentRequest"),
    ("invalid_role_for_evidence", m_evidence_role, "item", "ev-1", "RoleNotAllowed"),
    ("invalid_origin_for_system", m_system_origin, "item", "sys", "OriginNotAllowed"),
    ("invalid_future_turn", m_future_turn, "item", "late", "FutureTurn"),
    ("invalid_unknown_citation", m_unknown_citation, "item", "sys", "UnknownCitation"),
    ("invalid_empty_content", m_empty_content, "item", "ev-1", "EmptyContent"),
    ("invalid_duplicate_id", m_duplicate_id, "item", "ev-1", "DuplicateId"),
    ("invalid_optional_instruction", m_optional_instruction, "item", "sys", "OptionalRequiredItem"),
    ("invalid_evidence_without_source", m_evidence_without_source, "item", "ev-1", "InvalidSourceId"),
    ("invalid_supersede_forward", m_supersede_forward, "item", "ev-1", "InvalidSupersession"),
    ("invalid_turn_order", m_turn_order, "item", "c2", "TurnOutOfOrder"),
    ("invalid_relevance_range", m_relevance_range, "item", "ev-1", "RelevanceOutOfRange"),
    ("invalid_unexpected_citation", m_unexpected_citation, "item", "ev-1", "UnexpectedCitation"),
    ("invalid_unexpected_source", m_unexpected_source, "item", "conv-src", "UnexpectedSourceId"),
]


def task(name, description, expected, facts, req, previous=None):
    record = {
        "schema": TASK_SCHEMA,
        "task_id": name,
        "description": description,
        "expected_outcome": expected,
        "facts": [{"fact_id": fid, "text": text} for fid, text in facts],
        "request": req,
    }
    if previous is not None:
        record["previous_request"] = previous
    return record


TASKS = {
    "basic_profile": task("basic_profile", "Optional evidence competes for remaining capacity.", "assembled",
                          [("f-ev1", "Passage A: cache latency metric measured per shard.")], VALID["basic_profile"]),
    "blocked_mandatory": task("blocked_mandatory", "Mandatory instruction exceeds capacity.", "blocked", [],
                              VALID["blocked_mandatory"]),
    "duplicate_evidence": task("duplicate_evidence", "Identical evidence under two sources.", "assembled",
                               [("f-dup", DUPLICATE_TEXT)], VALID["duplicate_evidence"]),
    "superseded_history": task("superseded_history", "Superseded turn is removed; replacement is kept.", "assembled",
                               [("f-h2", "Follow-up instruction: use metric beta instead.")], VALID["superseded_history"]),
    "prefix_reuse": task("prefix_reuse", "Prefix reuse against a previous request.", "assembled",
                         [("f-h2a", "Assistant reply between turns.")], VALID["prefix_reuse"],
                         previous=VALID["prefix_reuse_previous"]),
    "exact_boundary": task("exact_boundary", "Mandatory charges equal capacity exactly.", "assembled",
                           [("f-sys", "System: exact fit.")], VALID["exact_boundary"]),
    "one_short_boundary": task("one_short_boundary", "Capacity one token short of mandatory charges.", "blocked", [],
                               VALID["one_short_boundary"]),
}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def write_tokenizer_fixtures():
    base = FIXTURES / "tokenizer"
    dump(base / "input.json", {"text": TOKENIZER_INPUT})
    dump(base / "llamacpp" / "tokenize_request.json", {"content": TOKENIZER_INPUT, "add_special": False, "parse_special": True})
    dump(base / "llamacpp" / "tokenize_response.json", {"tokens": [464, 2068, 7586, 21831]})
    dump(base / "llamacpp" / "models_response.json", {"object": "list", "data": [{"id": "fixture-model", "object": "model", "owned_by": "fixture"}]})
    dump(base / "llamacpp" / "models_other_model.json", {"object": "list", "data": [{"id": "other-model", "object": "model", "owned_by": "fixture"}]})
    dump(base / "vllm" / "tokenize_request.json", {"model": "fixture-model", "prompt": TOKENIZER_INPUT, "add_special_tokens": False})
    dump(base / "vllm" / "tokenize_response.json", {"count": 4, "max_model_len": 4096, "tokens": [464, 2068, 7586, 21831], "token_strs": None})
    dump(base / "vllm" / "models_response.json", {"object": "list", "data": [{"id": "fixture-model", "object": "model", "owned_by": "fixture"}]})
    dump(base / "vllm" / "models_other_model.json", {"object": "list", "data": [{"id": "other-model", "object": "model", "owned_by": "fixture"}]})


def main():
    manifest = {"valid": sorted(VALID), "tasks": sorted(TASKS), "invalid": {}}
    for name, request_record in VALID.items():
        dump(FIXTURES / "requests" / f"{name}.json", request_record)
    for name, task_record in TASKS.items():
        dump(FIXTURES / "tasks" / f"{name}.json", task_record)
    for name, mutator, layer, item_id, code in INVALID:
        record = base_invalid()
        mutator(record)
        dump(FIXTURES / "requests" / f"{name}.json", record)
        manifest["invalid"][name] = {"layer": layer, "item_id": item_id, "code": code}
    write_tokenizer_fixtures()
    dump(FIXTURES / "manifest.json", manifest)
    print(json.dumps({"valid": len(VALID), "tasks": len(TASKS), "invalid": len(INVALID)}))


if __name__ == "__main__":
    main()
