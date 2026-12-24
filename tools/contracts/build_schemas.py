import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "contracts"
DRAFT = "http://json-schema.org/draft-07/schema#"
HEX64 = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
ITEM_KINDS = ["system_instruction", "tool_schema", "conversation", "evidence", "current_request"]
ROLES = ["system", "developer", "user", "assistant", "tool"]
ORIGINS = ["operator", "user", "model", "tool", "retrieval"]
OUTCOMES = ["assembled", "over_budget", "blocked"]
STRATEGIES = ["full_context", "profiled"]
DECISIONS = ["retained", "excluded", "withheld"]
REASONS = ["mandatory", "mandatory_turn", "cited_by_retained", "selected", "full_context", "superseded",
           "duplicate", "below_minimum_utility", "budget_exhausted", "not_evaluated"]
REQUEST_CODES = ["UnsupportedSchema", "EmptyRequestId", "EmptyModelName", "ContextWindowTooLarge",
                 "MissingOutputReserve", "NoInputCapacity", "PolicyOutOfRange", "MissingCurrentRequest",
                 "MultipleCurrentTurns"]
ITEM_CODES = ["EmptyId", "DuplicateId", "EmptyContent", "ContentHashMismatch", "RoleNotAllowed",
              "OriginNotAllowed", "OptionalRequiredItem", "RelevanceOutOfRange", "InvalidSourceId",
              "UnexpectedSourceId", "DuplicateSourceId", "UnexpectedCitation", "UnknownCitation",
              "InvalidSupersession", "TurnOutOfOrder", "FutureTurn"]


def integer(minimum=0):
    return {"type": "integer", "minimum": minimum}


def string():
    return {"type": "string"}


def boolean():
    return {"type": "boolean"}


def enum(values):
    return {"type": "string", "enum": list(values)}


def nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


def array(items):
    return {"type": "array", "items": items}


def obj(properties, required=None):
    names = list(properties) if required is None else list(required)
    return {"type": "object", "properties": properties, "required": names, "additionalProperties": False}


def document(schema_id, title, root, definitions):
    body = {"$schema": DRAFT, "$id": schema_id, "title": title}
    body.update(root)
    body["definitions"] = definitions
    return body


def framing_schema():
    return obj({"tokens_per_message": integer(), "tokens_per_request": integer(), "basis": enum(["assumed", "measured"])})


def model_schema():
    return obj({"name": {"type": "string", "minLength": 1}, "context_window_tokens": integer(1), "framing": {"$ref": "#/definitions/framing"}})


def policy_schema():
    return obj({
        "ranking": enum(["density", "relevance"]),
        "minimum_utility_ppm": integer(),
        "recency_half_life_turns": integer(1),
        "approximation_margin_ppm": integer(),
    }, required=[])


def provenance_schema():
    return obj({
        "origin": enum(ORIGINS),
        "source_id": string(),
        "locator": string(),
        "title": string(),
    }, required=["origin"])


def request_definitions():
    content = {"oneOf": [
        obj({"type": {"const": "inline"}, "text": string()}),
        obj({"type": {"const": "file"}, "path": string(), "sha256": HEX64}),
    ]}
    item = obj({
        "id": string(),
        "kind": enum(ITEM_KINDS),
        "role": enum(ROLES),
        "provenance": {"$ref": "#/definitions/provenance"},
        "turn": integer(),
        "mandatory": boolean(),
        "relevance_ppm": integer(),
        "supersedes": array(string()),
        "cites": array(string()),
        "content": content,
    }, required=["id", "kind", "role", "provenance", "turn", "content"])
    request = obj({
        "schema": {"const": "context_profiler.request.v1"},
        "request_id": string(),
        "model": {"$ref": "#/definitions/model"},
        "output_reserve_tokens": integer(),
        "policy": {"$ref": "#/definitions/policy"},
        "items": array({"$ref": "#/definitions/item"}),
    }, required=["schema", "request_id", "model", "output_reserve_tokens", "items"])
    return {
        "framing": framing_schema(),
        "model": model_schema(),
        "policy": policy_schema(),
        "provenance": provenance_schema(),
        "item": item,
        "request": request,
    }


def build_request():
    return document("context_profiler.request.v1", "Context profiler request v1",
                    {"$ref": "#/definitions/request"}, request_definitions())


def build_task():
    definitions = request_definitions()
    definitions["fact"] = obj({"fact_id": string(), "text": string()})
    root = obj({
        "schema": {"const": "context_profiler.task.v1"},
        "task_id": string(),
        "description": string(),
        "expected_outcome": enum(OUTCOMES),
        "facts": array({"$ref": "#/definitions/fact"}),
        "request": {"$ref": "#/definitions/request"},
        "previous_request": {"$ref": "#/definitions/request"},
    }, required=["schema", "task_id", "description", "expected_outcome", "request"])
    return document("context_profiler.task.v1", "Context profiler comparison task v1", root, definitions)


def build_context():
    message = obj({
        "item_id": string(),
        "role": enum(ROLES),
        "trust": enum(["trusted", "untrusted"]),
        "source_ids": array(string()),
        "content": string(),
    }, required=["item_id", "role", "trust", "content"])
    citation = obj({
        "source_id": string(),
        "carrier_item_id": string(),
        "locator": string(),
        "title": string(),
    }, required=["source_id", "carrier_item_id"])
    root = obj({
        "schema": {"const": "context_profiler.context.v1"},
        "request_id": string(),
        "model": string(),
        "messages": array({"$ref": "#/definitions/message"}),
        "citations": array({"$ref": "#/definitions/citation"}),
    })
    return document("context_profiler.context.v1", "Assembled context v1", root,
                    {"message": message, "citation": citation})


def receipt_definitions():
    counter = obj({"name": string(), "model": nullable(string()), "exactness": enum(["exact", "approximate"]), "parameters": string()})
    token_count = obj({"count": integer(), "exactness": enum(["exact", "approximate"])})
    budget = obj({
        "context_window_tokens": integer(1),
        "output_reserve_tokens": integer(),
        "input_capacity_tokens": integer(),
        "framing": {"$ref": "#/definitions/framing"},
        "applied_margin_ppm": integer(),
        "input_tokens": token_count,
        "mandatory_charged_tokens": integer(),
        "optional_charged_tokens": integer(),
        "charged_input_tokens": integer(),
        "unused_input_tokens": integer(),
        "deficit_tokens": integer(),
    })
    selection = obj({
        "ranking": enum(["density", "relevance"]),
        "minimum_utility_ppm": integer(),
        "eligible_units": integer(),
        "admitted_units": integer(),
        "admitted_utility_ppm": integer(),
        "utility_upper_bound_ppm": integer(),
        "maximum_gap_ppm": integer(),
    })
    relevance = obj({"ppm": integer(), "basis": enum(["supplied", "lexical"])})
    item = obj({
        "id": string(),
        "kind": enum(ITEM_KINDS),
        "role": enum(ROLES),
        "provenance": {"$ref": "#/definitions/provenance"},
        "trust": enum(["trusted", "untrusted"]),
        "turn": integer(),
        "mandatory": boolean(),
        "content": obj({"sha256": HEX64, "bytes": integer()}),
        "tokens": token_count,
        "charged_tokens": integer(),
        "recency_ppm": integer(),
        "relevance": nullable({"$ref": "#/definitions/relevance"}),
        "utility_ppm": nullable(integer()),
        "decision": enum(DECISIONS),
        "reason": enum(REASONS),
        "related_ids": array(string()),
    })
    prefix = obj({
        "segments": array(obj({"item_id": string(), "chain_sha256": HEX64, "tokens": integer()})),
        "stable_segments": integer(),
        "stable_tokens": integer(),
        "stable_sha256": nullable(HEX64),
        "reuse": nullable(obj({
            "previous_request_id": string(),
            "reusable_segments": integer(),
            "reusable_tokens": integer(),
            "remaining_tokens": integer(),
            "cache_hit": enum(["measured", "not_measured"]),
        })),
    })
    notice = obj({
        "code": enum(["approximate_token_counts", "assumed_framing", "counter_model_mismatch",
                      "mixed_relevance_bases", "superseded_item_retained"]),
        "item_ids": array(string()),
        "detail": string(),
    })
    unmeasured = obj({"metric": string(), "reason": string()})
    provenance = provenance_schema()
    framing = framing_schema()
    receipt = obj({
        "schema": {"const": "context_profiler.receipt.v1"},
        "tool_version": string(),
        "request_id": string(),
        "request_sha256": HEX64,
        "strategy": enum(STRATEGIES),
        "outcome": enum(OUTCOMES),
        "counter": {"$ref": "#/definitions/counter"},
        "budget": {"$ref": "#/definitions/budget"},
        "selection": nullable({"$ref": "#/definitions/selection"}),
        "items": array({"$ref": "#/definitions/item"}),
        "prefix": nullable({"$ref": "#/definitions/prefix"}),
        "context_sha256": nullable(HEX64),
        "notices": array({"$ref": "#/definitions/notice"}),
        "unmeasured": array({"$ref": "#/definitions/unmeasured"}),
    })
    return receipt, {
        "counter": counter, "token_count": token_count, "framing": framing, "budget": budget,
        "selection": selection, "relevance": relevance, "provenance": provenance, "item": item,
        "prefix": prefix, "notice": notice, "unmeasured": unmeasured,
    }


def build_receipt():
    root, definitions = receipt_definitions()
    return document("context_profiler.receipt.v1", "Context profiler receipt v1", root, definitions)


def build_comparison():
    receipt_root, receipt_defs = receipt_definitions()
    retention = obj({"required": integer(), "retained": integer(), "lost": array(string())})
    citation_audit = obj({
        "references": integer(), "unresolved": array(string()), "misattributed": array(string()),
        "sources_available": integer(), "sources_retained": integer(),
    })
    budget_audit = obj({"recounted_charged_tokens": integer(), "matches_receipt": boolean(), "within_capacity": boolean()})
    audit = obj({
        "mandatory": {"$ref": "#/definitions/retention"},
        "role_changes": array(string()),
        "content_changes": array(string()),
        "order_violations": array(string()),
        "trust_violations": array(string()),
        "citations": citation_audit,
        "budget": budget_audit,
    })
    metrics = obj({
        "outcome": enum(OUTCOMES),
        "receipt_sha256": HEX64,
        "input_tokens": {"$ref": "#/definitions/token_count"},
        "charged_input_tokens": integer(),
        "input_capacity_tokens": integer(),
        "audit": nullable({"$ref": "#/definitions/audit"}),
        "facts": nullable({"$ref": "#/definitions/retention"}),
        "prefix_reuse": nullable({"$ref": "#/definitions/prefix_reuse"}),
    })
    reduction = obj({"tokens": integer(), "ppm": integer()}, required=["tokens", "ppm"])
    aggregate = obj({"tasks": integer(), "full_context_tokens": integer(), "profiled_tokens": integer(), "reduction": nullable(reduction)})
    totals = obj({"required": integer(), "retained": integer()})
    failure = obj({
        "strategy": enum(STRATEGIES),
        "code": enum(["over_budget", "blocked", "unexpected_outcome", "fact_lost", "audit_violation"]),
        "detail": string(),
    })
    task = obj({
        "task_id": string(),
        "expected_outcome": enum(OUTCOMES),
        "full_context": {"$ref": "#/definitions/metrics"},
        "profiled": {"$ref": "#/definitions/metrics"},
        "token_reduction": nullable(reduction),
        "failures": array(failure),
    })
    summary = obj({
        "tasks": integer(),
        "profiled_assembled": integer(),
        "profiled_blocked": integer(),
        "full_context_over_budget": integer(),
        "reduction_all": aggregate,
        "reduction_feasible_baseline": aggregate,
        "mandatory": totals,
        "citations": totals,
        "facts": totals,
    })
    acceptance = obj({
        "zero_lost_mandatory": boolean(),
        "zero_role_changes": boolean(),
        "zero_content_changes": boolean(),
        "order_and_trust_preserved": boolean(),
        "citation_integrity": boolean(),
        "valid_token_budgets": boolean(),
        "expected_outcomes": boolean(),
    })
    root = obj({
        "schema": {"const": "context_profiler.comparison.v1"},
        "tool_version": string(),
        "evidence_class": enum(["simulated", "live_inference"]),
        "counter": {"$ref": "#/definitions/counter"},
        "tasks": array({"$ref": "#/definitions/task"}),
        "summary": summary,
        "acceptance": acceptance,
        "unmeasured": array({"$ref": "#/definitions/unmeasured"}),
    })
    definitions = dict(receipt_defs)
    definitions.update({
        "retention": retention, "audit": audit, "metrics": metrics, "task": task,
        "prefix_reuse": receipt_defs["prefix"]["properties"]["reuse"]["anyOf"][0],
        "token_count": receipt_defs["token_count"],
    })
    return document("context_profiler.comparison.v1", "Context profiler comparison report v1", root, definitions)


def projection_schema():
    return obj({
        "outcome": enum(OUTCOMES),
        "budget": obj({
            "input_capacity_tokens": integer(),
            "charged_input_tokens": integer(),
            "mandatory_charged_tokens": integer(),
            "optional_charged_tokens": integer(),
            "input_tokens": integer(),
        }),
        "items": array(obj({
            "id": string(),
            "decision": enum(DECISIONS),
            "reason": enum(REASONS),
            "tokens": integer(),
            "charged_tokens": integer(),
            "utility_ppm": nullable(integer()),
            "recency_ppm": integer(),
            "related_ids": array(string()),
        })),
        "selection": nullable(obj({
            "ranking": enum(["density", "relevance"]),
            "minimum_utility_ppm": integer(),
            "eligible_units": integer(),
            "admitted_units": integer(),
            "admitted_utility_ppm": integer(),
            "utility_upper_bound_ppm": integer(),
            "maximum_gap_ppm": integer(),
        })),
        "prefix": nullable(obj({
            "stable_segments": integer(),
            "stable_tokens": integer(),
            "stable_sha256": nullable(HEX64),
            "reuse": nullable(obj({
                "reusable_segments": integer(),
                "reusable_tokens": integer(),
                "remaining_tokens": integer(),
                "cache_hit": enum(["measured", "not_measured"]),
            })),
        })),
    })


def build_qualification():
    root = {
        "type": "object",
        "required": ["schema", "fixture", "oracle", "result"],
        "properties": {
            "schema": {"const": "context_profiler.qualification.v1"},
            "fixture": string(),
            "oracle": string(),
            "result": enum(["normalized", "rejected"]),
            "counter": obj({"name": string(), "bytes_per_token": integer(1)}),
            "strategies": obj({"full_context": {"$ref": "#/definitions/projection"}, "profiled": {"$ref": "#/definitions/projection"}}),
            "messages": array(obj({"item_id": string(), "role": enum(ROLES), "trust": enum(["trusted", "untrusted"]),
                                   "source_ids": array(string()), "content": string()}, required=["item_id", "role", "trust", "source_ids", "content"])),
            "citations": array(obj({"source_id": string(), "carrier_item_id": string()})),
            "rejection": nullable(obj({"layer": enum(["request", "item"]), "code": enum(REQUEST_CODES + ITEM_CODES), "item_id": nullable(string())})),
            "previous_fixture": string(),
        },
        "allOf": [
            {"if": {"properties": {"result": {"const": "normalized"}}}, "then": {"required": ["counter", "strategies", "messages", "citations"]}},
            {"if": {"properties": {"result": {"const": "rejected"}}}, "then": {"required": ["rejection"]}},
        ],
    }
    return document("context_profiler.qualification.v1", "Oracle qualification expectation v1", root,
                    {"projection": projection_schema()})


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    builders = {
        "context_profiler.request.v1": build_request,
        "context_profiler.task.v1": build_task,
        "context_profiler.context.v1": build_context,
        "context_profiler.receipt.v1": build_receipt,
        "context_profiler.comparison.v1": build_comparison,
        "context_profiler.qualification.v1": build_qualification,
    }
    for name, builder in builders.items():
        (OUT / f"{name}.schema.json").write_text(json.dumps(builder(), indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(json.dumps(sorted(builders)))


if __name__ == "__main__":
    main()
