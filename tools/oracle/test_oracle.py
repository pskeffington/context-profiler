import json
import random
import unittest
from pathlib import Path

import context_oracle as oracle

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
FRAMING = {"tokens_per_message": 2, "tokens_per_request": 3, "basis": "assumed"}
WORDS = ["cache", "latency", "metric", "shard", "replica", "budget", "token", "index",
         "driver", "release", "notes", "passage", "summary", "policy", "window", "prefix",
         "segment", "report", "alpha", "beta"]


def load_request(name):
    return json.loads((FIXTURES / "requests" / f"{name}.json").read_text(encoding="utf-8"))


def retained_ids(result):
    return {entry["id"] for entry in result["items"] if entry["decision"] == "retained"}


def item_record(result, identifier):
    return next(entry for entry in result["items"] if entry["id"] == identifier)


class BudgetArithmeticTests(unittest.TestCase):
    def test_charge_without_margin(self):
        measured = oracle.measure_text("a" * 40, FRAMING, 0)
        self.assertEqual((measured["count"], measured["framed"], measured["charged"]), (10, 12, 12))

    def test_margin_rounds_up_before_framing(self):
        self.assertEqual(oracle.measure_text("a" * 40, FRAMING, 150000)["charged"], 14)
        self.assertEqual(oracle.measure_text("a" * 20, FRAMING, 150000)["charged"], 8)

    def test_margin_never_reduces_charge(self):
        rng = random.Random(7)
        for _ in range(500):
            text = "x" * rng.randint(1, 900)
            measured = oracle.measure_text(text, FRAMING, rng.choice([0, 150000, 1000000]))
            self.assertGreaterEqual(measured["charged"], measured["count"] + FRAMING["tokens_per_message"])

    def test_fractional_bound_worked_examples(self):
        units = [
            {"index": 0, "charge": 2, "utility": 10, "turn": 0},
            {"index": 1, "charge": 3, "utility": 9, "turn": 0},
            {"index": 2, "charge": 4, "utility": 4, "turn": 0},
        ]
        self.assertEqual(oracle.fractional_bound(units, 0), 0)
        self.assertEqual(oracle.fractional_bound(units, 4), 16)
        self.assertEqual(oracle.fractional_bound(units, 5), 19)
        self.assertEqual(oracle.fractional_bound(units, 9), 23)

    def test_boundary_extends_only_when_prefix_occurs_in_text(self):
        digest = "a" * 64
        self.assertEqual(oracle.select_boundary("no marker here", digest), "a" * 8)
        self.assertEqual(oracle.select_boundary("x" + "a" * 8, digest), "a" * 9)

    def test_canonical_text_ignores_line_endings_and_edge_blank_lines(self):
        self.assertEqual(oracle.canonical_text("a  \r\nb\n\n"), oracle.canonical_text("a\nb"))
        self.assertEqual(oracle.canonical_text("a\n\nb"), "a\n\nb")

    def test_terms_are_lowercased_alphanumeric_runs(self):
        self.assertEqual(oracle.extract_terms("What is the Cache-latency?"),
                         {"what", "is", "the", "cache", "latency"})


class FixtureOutcomeTests(unittest.TestCase):
    def test_basic_profile_selection_and_bound(self):
        result = oracle.evaluate(load_request("basic_profile"), "profiled")
        self.assertEqual(retained_ids(result), {"sys", "h1-user", "h1-assistant", "ev-1", "current"})
        self.assertEqual(item_record(result, "tool-search")["reason"], "budget_exhausted")
        self.assertEqual(item_record(result, "ev-2")["reason"], "budget_exhausted")
        selection = result["selection"]
        self.assertEqual(selection["admitted_utility_ppm"], 1466666)
        self.assertEqual(selection["utility_upper_bound_ppm"], 1588541)
        self.assertEqual(selection["maximum_gap_ppm"], 76721)
        self.assertEqual(result["budget"]["charged_input_tokens"], 147)

    def test_exact_boundary_fits_and_one_token_less_blocks(self):
        exact = oracle.evaluate(load_request("exact_boundary"), "profiled")
        self.assertEqual(exact["outcome"], "assembled")
        self.assertEqual(item_record(exact, "ev-1")["reason"], "budget_exhausted")
        blocked = oracle.evaluate(load_request("one_short_boundary"), "profiled")
        self.assertEqual(blocked["outcome"], "blocked")
        self.assertEqual(blocked["messages"], [])
        self.assertIsNone(blocked["selection"])
        self.assertIsNone(blocked["prefix"])
        self.assertTrue(all(entry["decision"] == "withheld" for entry in blocked["items"] if entry["id"] == "sys"))

    def test_duplicate_evidence_keeps_one_body_and_carries_both_sources(self):
        result = oracle.evaluate(load_request("duplicate_evidence"), "profiled")
        duplicate = item_record(result, "ev-2")
        self.assertEqual((duplicate["decision"], duplicate["reason"], duplicate["related_ids"]),
                         ("excluded", "duplicate", ["ev-1"]))
        message = next(message for message in result["messages"] if message["item_id"] == "ev-1")
        self.assertEqual(message["source_ids"], ["doc-a", "doc-b"])
        self.assertEqual(sorted(citation["source_id"] for citation in result["citations"]), ["doc-a", "doc-b"])

    def test_superseded_turn_is_removed_and_replacement_related(self):
        result = oracle.evaluate(load_request("superseded_history"), "profiled")
        removed = item_record(result, "h1")
        self.assertEqual((removed["decision"], removed["reason"], removed["related_ids"]),
                         ("excluded", "superseded", ["h2"]))
        self.assertEqual(item_record(result, "h2")["decision"], "retained")

    def test_cited_superseded_evidence_is_kept_for_its_citation(self):
        result = oracle.evaluate(load_request("cited_superseded"), "profiled")
        self.assertEqual(item_record(result, "ev-old")["reason"], "cited_by_retained")
        self.assertEqual(item_record(result, "ev-old")["related_ids"], ["sys"])
        self.assertIn("ev-old", retained_ids(result))

    def test_zero_utility_evidence_is_excluded_despite_capacity(self):
        result = oracle.evaluate(load_request("zero_utility"), "profiled")
        excluded = item_record(result, "ev-zero")
        self.assertEqual((excluded["decision"], excluded["reason"]), ("excluded", "below_minimum_utility"))
        self.assertEqual(item_record(result, "ev-high")["decision"], "retained")

    def test_lexical_scores_follow_document_frequency_weights(self):
        result = oracle.evaluate(load_request("lexical_profile"), "profiled")
        self.assertEqual(item_record(result, "ev-a")["utility_ppm"], 1000000)
        self.assertEqual(item_record(result, "ev-c")["utility_ppm"], 200000)
        self.assertEqual((item_record(result, "ev-b")["reason"]), "below_minimum_utility")

    def test_prefix_reuse_counts_common_leading_segments(self):
        current = oracle.evaluate(load_request("prefix_reuse"), "profiled")
        previous = oracle.evaluate(load_request("prefix_reuse_previous"), "profiled")
        reuse = oracle.evaluate(load_request("prefix_reuse"), "profiled", previous)["prefix"]["reuse"]
        self.assertEqual(reuse["reusable_segments"], 3)
        self.assertEqual(reuse["reusable_tokens"], sum(s["tokens"] for s in current["segments"][:3]))
        self.assertEqual(reuse["cache_hit"], "not_measured")

    def test_margin_profile_charges(self):
        result = oracle.evaluate(load_request("margin_profile"), "profiled")
        self.assertEqual(item_record(result, "sys")["charged_tokens"], 14)
        self.assertEqual(item_record(result, "ev-1")["tokens"], 24)
        self.assertEqual(item_record(result, "ev-1")["charged_tokens"], 30)
        self.assertEqual(item_record(result, "current")["charged_tokens"], 8)
        self.assertEqual(result["budget"]["charged_input_tokens"], 3 + 14 + 30 + 8)

    def test_full_context_reports_overflow_without_selection(self):
        result = oracle.evaluate(load_request("basic_profile"), "full_context")
        self.assertEqual(result["outcome"], "over_budget")
        self.assertIsNone(result["selection"])
        self.assertTrue(all(entry["utility_ppm"] is None for entry in result["items"]))


def random_text(rng, low, high):
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(low, high))) + "."


def random_request(rng, index):
    window = rng.randint(160, 700)
    reserve = rng.randint(1, window // 4)
    framing = {"tokens_per_message": rng.randint(0, 6), "tokens_per_request": rng.randint(0, 8), "basis": "assumed"}
    current_turn = rng.randint(2, 6)
    evidence_count = rng.randint(0, 5)
    sources = [f"doc-{k}" for k in range(evidence_count)]
    evidence_texts = []
    specs = []
    for k in range(evidence_count):
        if evidence_texts and rng.random() < 0.25:
            text = rng.choice(evidence_texts)
        else:
            text = random_text(rng, 3, 25)
        evidence_texts.append(text)
        role, origin = rng.choice([("tool", "retrieval"), ("user", "retrieval"), ("tool", "tool"), ("user", "user")])
        spec = {"id": f"ev-{k}", "kind": "evidence", "role": role, "origin": origin, "turn": rng.randint(0, current_turn),
                "text": text, "source_id": sources[k], "relevance": rng.choice([None, rng.randint(0, oracle.PPM)])}
        specs.append(spec)
    conversation_turns = sorted(rng.randint(1, current_turn) for _ in range(rng.randint(0, 5)))
    conversation = []
    for k, turn in enumerate(conversation_turns):
        role, origin = rng.choice([("user", "user"), ("assistant", "model"), ("tool", "tool")])
        conversation.append({"id": f"conv-{k}", "kind": "conversation", "role": role, "origin": origin, "turn": turn,
                             "text": random_text(rng, 3, 20), "source_id": None,
                             "relevance": rng.choice([None, rng.randint(0, oracle.PPM)]),
                             "mandatory": rng.random() < 0.1})
    ordered = list(conversation)
    for spec in specs:
        ordered.insert(rng.randint(0, len(ordered)), spec)
    system_cites = rng.sample(sources, rng.randint(0, len(sources))) if sources else []
    records = [{"id": "sys", "kind": "system_instruction", "role": "system", "origin": "operator", "turn": 0,
                "text": random_text(rng, 4, 25), "source_id": None, "relevance": None, "cites": system_cites}]
    if rng.random() < 0.6:
        records.append({"id": "tool-0", "kind": "tool_schema", "role": "developer", "origin": "operator", "turn": 0,
                        "text": random_text(rng, 4, 15), "source_id": None,
                        "relevance": rng.choice([None, rng.randint(0, oracle.PPM)])})
    records.extend(ordered)
    records.append({"id": "current", "kind": "current_request", "role": "user", "origin": "user", "turn": current_turn,
                    "text": random_text(rng, 3, 12), "source_id": None, "relevance": None})
    items = []
    for position, spec in enumerate(records):
        record = {"id": spec["id"], "kind": spec["kind"], "role": spec["role"], "turn": spec["turn"],
                  "provenance": {"origin": spec["origin"]}, "content": {"type": "inline", "text": spec["text"]}}
        if spec.get("source_id") is not None:
            record["provenance"]["source_id"] = spec["source_id"]
        if spec.get("relevance") is not None:
            record["relevance_ppm"] = spec["relevance"]
        if spec.get("cites"):
            record["cites"] = spec["cites"]
        if spec.get("mandatory"):
            record["mandatory"] = True
        items.append(record)
    for position in range(1, len(items)):
        if rng.random() < 0.15:
            earlier = [entry["id"] for entry in items[:position] if entry["kind"] in ("conversation", "evidence")]
            if earlier:
                items[position]["supersedes"] = [rng.choice(earlier)]
    return {
        "schema": oracle.REQUEST_SCHEMA,
        "request_id": f"random-{index}",
        "model": {"name": "random-model", "context_window_tokens": window, "framing": framing},
        "output_reserve_tokens": reserve,
        "policy": {"ranking": rng.choice(["density", "relevance"]), "minimum_utility_ppm": rng.choice([0, 100000, 400000]),
                   "recency_half_life_turns": rng.randint(1, 8), "approximation_margin_ppm": rng.choice([0, 150000])},
        "items": items,
    }


def invariant_failures(request):
    failures = []
    normalized = oracle.normalize_request(request)
    items = normalized["items"]
    window = request["model"]["context_window_tokens"]
    reserve = request["output_reserve_tokens"]
    framing = request["model"]["framing"]
    capacity = window - reserve
    profiled = oracle.evaluate(request, "profiled")
    if json.dumps(profiled, sort_keys=True) != json.dumps(oracle.evaluate(request, "profiled"), sort_keys=True):
        failures.append("nondeterministic profiled evaluation")
    retained = {entry["id"] for entry in profiled["items"] if entry["decision"] == "retained"}
    if profiled["outcome"] == "blocked":
        if profiled["budget"]["mandatory_charged_tokens"] + framing["tokens_per_request"] <= capacity:
            failures.append("blocked without mandatory overflow")
        return failures
    if profiled["budget"]["charged_input_tokens"] > capacity:
        failures.append("charged input exceeds capacity")
    for entry in items:
        if entry["mandatory"] and entry["id"] not in retained:
            failures.append(f"mandatory item lost: {entry['id']}")
    if profiled["selection"] is not None:
        selection = profiled["selection"]
        if not 0 <= selection["maximum_gap_ppm"] <= oracle.PPM:
            failures.append("gap outside [0, PPM]")
        if selection["admitted_utility_ppm"] > selection["utility_upper_bound_ppm"]:
            failures.append("admitted utility exceeds bound")
    seen = set()
    for entry in items:
        if entry["kind"] == "evidence" and entry["id"] in retained and not entry["mandatory"]:
            key = (entry["role"], oracle.canonical_text(entry["text"]), tuple(sorted(entry["cites"])))
            if key in seen:
                failures.append(f"duplicate evidence retained: {entry['id']}")
            seen.add(key)
    cited_by_retained = set()
    for entry in items:
        if entry["id"] in retained:
            cited_by_retained.update(entry["cites"])
    superseded_ids = {identifier for entry in items for identifier in entry["supersedes"]}
    for entry in items:
        if entry["kind"] == "evidence" and entry["id"] in superseded_ids and not entry["mandatory"]:
            if entry["id"] in retained and entry["source_id"] not in cited_by_retained:
                failures.append(f"superseded evidence retained without citation: {entry['id']}")
    layers = {"system_instruction": 0, "tool_schema": 1, "conversation": 2, "evidence": 3, "current_request": 4}
    previous_layer = -1
    for message in profiled["messages"]:
        entry = next(e for e in items if e["id"] == message["item_id"])
        layer = layers[entry["kind"]]
        if entry["kind"] == "conversation" and entry["turn"] == normalized["current"]:
            layer = 4
        if layer < previous_layer:
            failures.append(f"message order violated at {entry['id']}")
        previous_layer = layer
    citation_sources = {citation["source_id"] for citation in profiled["citations"]}
    for message in profiled["messages"]:
        entry = next(e for e in items if e["id"] == message["item_id"])
        for cited in entry["cites"]:
            if cited not in citation_sources:
                failures.append(f"citation missing for {entry['id']} -> {cited}")
    full = oracle.evaluate(request, "full_context")
    over = full["budget"]["charged_input_tokens"] > capacity
    if over != (full["outcome"] == "over_budget"):
        failures.append("full-context outcome inconsistent with charge")
    return failures


def brute_force_optimum(candidates, capacity, policy):
    by_index = {candidate["index"]: candidate for candidate in candidates}
    forced = set()
    for candidate in candidates:
        if candidate["mandatory"]:
            forced.add(candidate["index"])
            forced |= candidate["requires"]
    forced_cost = sum(by_index[index]["charge"] for index in forced)
    if forced_cost > capacity:
        return None
    residual = capacity - forced_cost
    threshold = max(policy["minimum_utility_ppm"], 1)
    optional = [index for index in by_index if index not in forced]
    eligible = [index for index in optional if by_index[index]["utility"] >= threshold]
    eligible_set = set(eligible)
    best = 0
    for mask in range(1 << len(eligible)):
        chosen = {eligible[k] for k in range(len(eligible)) if mask >> k & 1}
        closure = set(chosen)
        for index in chosen:
            closure |= by_index[index]["requires"]
        closure -= forced
        if sum(by_index[index]["charge"] for index in closure) <= residual:
            best = max(best, sum(by_index[index]["utility"] for index in closure if index in eligible_set))
    return best


def random_candidates(rng):
    count = rng.randint(1, 9)
    carriers = list(range(count // 2))
    candidates = []
    for index in range(count):
        requires = set()
        if index >= len(carriers) and carriers and rng.random() < 0.5:
            requires = set(rng.sample(carriers, rng.randint(1, len(carriers))))
        candidates.append({
            "index": index,
            "mandatory": rng.random() < 0.15,
            "utility": rng.choice([0, rng.randint(1, oracle.PPM)]),
            "charge": rng.randint(1, 40),
            "turn": rng.randint(0, 5),
            "requires": requires,
        })
    capacity = rng.randint(0, sum(candidate["charge"] for candidate in candidates))
    policy = {"ranking": rng.choice(["density", "relevance"]), "minimum_utility_ppm": rng.choice([0, 100000, 500000])}
    return candidates, capacity, policy


class RandomizedInvariantTests(unittest.TestCase):
    def test_random_requests_satisfy_invariants(self):
        rng = random.Random(20261224)
        failures = []
        for index in range(200):
            failures.extend(f"case {index}: {failure}" for failure in invariant_failures(random_request(rng, index)))
        self.assertEqual(failures, [])

    def test_greedy_never_exceeds_optimum_or_bound(self):
        rng = random.Random(20261225)
        checked = 0
        optimal = 0
        for _ in range(300):
            candidates, capacity, policy = random_candidates(rng)
            optimum = brute_force_optimum(candidates, capacity, policy)
            allocation = oracle.allocate_profiled(candidates, capacity, policy)
            if optimum is None:
                self.assertEqual(allocation["outcome"], "blocked")
                continue
            self.assertEqual(allocation["outcome"], "assembled")
            selection = allocation["selection"]
            self.assertLessEqual(selection["admitted_utility_ppm"], optimum)
            self.assertLessEqual(optimum, selection["utility_upper_bound_ppm"])
            self.assertGreaterEqual(selection["maximum_gap_ppm"], 0)
            checked += 1
            optimal += selection["admitted_utility_ppm"] == optimum
        self.assertGreater(checked, 0)
        print(f"\ngreedy matched the brute-force optimum in {optimal} of {checked} feasible instances")


class ExpectedRecordTests(unittest.TestCase):
    def test_stored_expectations_match_the_oracle(self):
        manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
        previous = {"prefix_reuse": "prefix_reuse_previous"}
        for name in manifest["valid"]:
            stored = json.loads((FIXTURES / "expected" / f"{name}.json").read_text(encoding="utf-8"))
            prior = load_request(previous[name]) if name in previous else None
            fresh = oracle.qualification_record(name, load_request(name), prior)
            self.assertEqual(stored, json.loads(json.dumps(fresh)), name)
        for name, intent in manifest["invalid"].items():
            stored = json.loads((FIXTURES / "expected" / f"{name}.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["rejection"], {"layer": intent["layer"], "code": intent["code"], "item_id": intent["item_id"]}, name)


if __name__ == "__main__":
    unittest.main()
