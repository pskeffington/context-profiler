import hashlib
from fractions import Fraction

PPM = 1_000_000
BYTES_PER_TOKEN = 4
ORACLE_VERSION = "m01.1-oracle-1"
REQUEST_SCHEMA = "context_profiler.request.v1"
PREFIX_DOMAIN = "context_profiler.prefix.v1"
MAXIMUM_CONTEXT_WINDOW = 1_000_000_000
MAXIMUM_HALF_LIFE = 1_000_000
MINIMUM_BOUNDARY_LENGTH = 8
SOURCE_CHARACTERS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._:-")
DEFAULT_POLICY = {
    "ranking": "density",
    "minimum_utility_ppm": 0,
    "recency_half_life_turns": 4,
    "approximation_margin_ppm": 150000,
}
ROLE_RULES = {
    "system_instruction": frozenset({"system", "developer"}),
    "tool_schema": frozenset({"system", "developer"}),
    "conversation": frozenset({"user", "assistant", "tool"}),
    "evidence": frozenset({"user", "tool"}),
    "current_request": frozenset({"user"}),
}
ORIGIN_RULES = {
    "system_instruction": frozenset({"operator"}),
    "tool_schema": frozenset({"operator"}),
    "evidence": frozenset({"retrieval", "tool", "user"}),
    "current_request": frozenset({"user"}),
}
CONVERSATION_ORIGIN = {"user": "user", "assistant": "model", "tool": "tool"}
REQUIRED_KINDS = frozenset({"system_instruction", "current_request"})
CITATION_FORBIDDEN = frozenset({"evidence", "tool_schema"})
UNIT_ORDER = {"instruction": 0, "tool_schema": 1, "history": 2, "evidence": 3, "current_turn": 4}
RANKED_UNITS = frozenset({"tool_schema", "history", "evidence"})
ADMITTING = frozenset({"mandatory", "cited_by_retained", "selected", "full_context"})


class Rejection(Exception):
    def __init__(self, layer, code, item_id=None):
        super().__init__(code)
        self.layer = layer
        self.code = code
        self.item_id = item_id

    def as_record(self):
        return {"layer": self.layer, "code": self.code, "item_id": self.item_id}


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def ceil_div(numerator, denominator):
    return -(-numerator // denominator)


def option_max(left, right):
    if left is None:
        return right
    if right is None:
        return left
    return max(left, right)


def extract_terms(text):
    terms = set()
    current = []
    for character in text:
        if character.isalnum():
            current.append(character.lower())
        elif current:
            terms.add("".join(current))
            current = []
    if current:
        terms.add("".join(current))
    return terms


def canonical_text(text):
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines).strip("\n")


def origin_allowed(kind, role, origin):
    if kind == "conversation":
        return CONVERSATION_ORIGIN.get(role) == origin
    return origin in ORIGIN_RULES[kind]


def trust_of(kind, origin):
    if kind == "evidence":
        return "untrusted"
    if origin in ("operator", "user"):
        return "trusted"
    return "untrusted"


def resolve_policy(raw):
    merged = dict(DEFAULT_POLICY)
    merged.update(raw or {})
    return merged


def validate_envelope(request):
    if request.get("schema") != REQUEST_SCHEMA:
        raise Rejection("request", "UnsupportedSchema")
    if not request["request_id"].strip():
        raise Rejection("request", "EmptyRequestId")
    model = request["model"]
    if not model["name"].strip():
        raise Rejection("request", "EmptyModelName")
    window = model["context_window_tokens"]
    framing = model["framing"]
    if window > MAXIMUM_CONTEXT_WINDOW:
        raise Rejection("request", "ContextWindowTooLarge")
    reserve = request["output_reserve_tokens"]
    if reserve == 0:
        raise Rejection("request", "MissingOutputReserve")
    if reserve + framing["tokens_per_request"] + framing["tokens_per_message"] >= window:
        raise Rejection("request", "NoInputCapacity")
    policy = resolve_policy(request.get("policy"))
    if policy["minimum_utility_ppm"] > PPM:
        raise Rejection("request", "PolicyOutOfRange")
    if policy["approximation_margin_ppm"] > PPM:
        raise Rejection("request", "PolicyOutOfRange")
    if not 1 <= policy["recency_half_life_turns"] <= MAXIMUM_HALF_LIFE:
        raise Rejection("request", "PolicyOutOfRange")
    return policy


def classify_item(raw, index):
    identifier = raw["id"]
    kind = raw["kind"]
    role = raw["role"]
    provenance = raw["provenance"]
    origin = provenance["origin"]
    source_id = provenance.get("source_id")
    cites = raw.get("cites", [])
    if not identifier.strip():
        raise Rejection("item", "EmptyId", identifier)
    if role not in ROLE_RULES[kind]:
        raise Rejection("item", "RoleNotAllowed", identifier)
    if not origin_allowed(kind, role, origin):
        raise Rejection("item", "OriginNotAllowed", identifier)
    if kind in REQUIRED_KINDS and raw.get("mandatory") is False:
        raise Rejection("item", "OptionalRequiredItem", identifier)
    relevance = raw.get("relevance_ppm")
    if relevance is not None and relevance > PPM:
        raise Rejection("item", "RelevanceOutOfRange", identifier)
    if kind in CITATION_FORBIDDEN and cites:
        raise Rejection("item", "UnexpectedCitation", identifier)
    if kind == "evidence":
        if not source_id or not set(source_id) <= SOURCE_CHARACTERS:
            raise Rejection("item", "InvalidSourceId", identifier)
    elif source_id is not None:
        raise Rejection("item", "UnexpectedSourceId", identifier)
    content = raw["content"]
    if content["type"] != "inline":
        raise NotImplementedError("the oracle evaluates inline content only")
    text = content["text"]
    if not text.strip():
        raise Rejection("item", "EmptyContent", identifier)
    mandatory = raw.get("mandatory")
    if mandatory is None:
        mandatory = kind in REQUIRED_KINDS
    return {
        "index": index,
        "id": identifier,
        "kind": kind,
        "role": role,
        "origin": origin,
        "source_id": source_id,
        "turn": raw["turn"],
        "mandatory": mandatory,
        "relevance": relevance,
        "supersedes": raw.get("supersedes", []),
        "cites": cites,
        "text": text,
    }


def normalize_request(request):
    policy = validate_envelope(request)
    items = [classify_item(raw, index) for index, raw in enumerate(request["items"])]
    current_turns = {entry["turn"] for entry in items if entry["kind"] == "current_request"}
    if len(current_turns) > 1:
        raise Rejection("request", "MultipleCurrentTurns")
    if not current_turns:
        raise Rejection("request", "MissingCurrentRequest")
    current = next(iter(current_turns))
    latest = 0
    for entry in items:
        if entry["turn"] > current:
            raise Rejection("item", "FutureTurn", entry["id"])
        if entry["kind"] in ("conversation", "current_request"):
            if entry["turn"] < latest:
                raise Rejection("item", "TurnOutOfOrder", entry["id"])
            latest = entry["turn"]
    item_ids = set()
    source_ids = set()
    for entry in items:
        for superseded in entry["supersedes"]:
            if superseded not in item_ids:
                raise Rejection("item", "InvalidSupersession", entry["id"])
        if entry["id"] in item_ids:
            raise Rejection("item", "DuplicateId", entry["id"])
        item_ids.add(entry["id"])
        if entry["source_id"] is not None:
            if entry["source_id"] in source_ids:
                raise Rejection("item", "DuplicateSourceId", entry["id"])
            source_ids.add(entry["source_id"])
    for entry in items:
        for cited in entry["cites"]:
            if cited not in source_ids:
                raise Rejection("item", "UnknownCitation", entry["id"])
    return {"policy": policy, "current": current, "items": items}


def unit_kind_of(entry, current):
    kind = entry["kind"]
    if kind == "system_instruction":
        return "instruction"
    if kind == "tool_schema":
        return "tool_schema"
    if kind == "evidence":
        return "evidence"
    if kind == "current_request":
        return "current_turn"
    return "current_turn" if entry["turn"] == current else "history"


def build_units(items, current):
    units = []
    by_turn = {}
    for entry in items:
        unit_kind = unit_kind_of(entry, current)
        grouped = unit_kind in ("history", "current_turn")
        if grouped and entry["turn"] in by_turn:
            unit = units[by_turn[entry["turn"]]]
            unit["members"].append(entry["index"])
            unit["mandatory"] = unit["mandatory"] or entry["mandatory"]
            unit["supplied"] = option_max(unit["supplied"], entry["relevance"])
            continue
        if grouped:
            by_turn[entry["turn"]] = len(units)
        units.append({
            "kind": unit_kind,
            "members": [entry["index"]],
            "turn": entry["turn"],
            "mandatory": entry["mandatory"],
            "supplied": entry["relevance"],
        })
    units.sort(key=lambda unit: (UNIT_ORDER[unit["kind"]], unit["members"][0]))
    for position, unit in enumerate(units):
        unit["index"] = position
    return units


def find_superseded(items, units):
    replacements = {}
    for entry in items:
        for superseded in entry["supersedes"]:
            replacements.setdefault(superseded, set()).add(entry["id"])
    candidates = {}
    for unit in units:
        if unit["mandatory"]:
            continue
        members = [items[i] for i in unit["members"]]
        if all(member["id"] in replacements for member in members):
            related = set()
            for member in members:
                related |= replacements[member["id"]]
            candidates[unit["index"]] = sorted(related)
    cited = set()
    for unit in units:
        if unit["index"] not in candidates:
            for i in unit["members"]:
                cited.update(items[i]["cites"])
    kept = {}
    for index, related in candidates.items():
        sources = [items[i]["source_id"] for i in units[index]["members"] if items[i]["source_id"] is not None]
        if not any(source in cited for source in sources):
            kept[index] = related
    return kept


def duplicate_rank(units, unit_index):
    unit = units[unit_index]
    supplied = -1 if unit["supplied"] is None else unit["supplied"]
    return (unit["mandatory"], supplied, unit["turn"], -unit_index)


def find_duplicates(items, units, superseded):
    groups = {}
    for unit in units:
        if unit["index"] in superseded:
            continue
        members = [items[i] for i in unit["members"]]
        key = (
            unit["kind"],
            tuple((m["role"], canonical_text(m["text"]), tuple(sorted(m["cites"]))) for m in members),
        )
        groups.setdefault(key, []).append(unit["index"])
    representatives = {}
    for members in groups.values():
        representative = max(members, key=lambda index: duplicate_rank(units, index))
        for member in members:
            if member != representative and not units[member]["mandatory"]:
                representatives[member] = representative
    return representatives


def build_carriers(items, units, superseded, representatives):
    owner_of = {}
    for unit in units:
        for i in unit["members"]:
            if items[i]["source_id"] is not None:
                owner_of[items[i]["source_id"]] = unit["index"]
    carriers = {}
    for source, owner in owner_of.items():
        if owner in superseded:
            continue
        carriers[source] = representatives.get(owner, owner)
    return carriers


def carried_sources(entry, unit_index, carriers):
    own = entry["source_id"]
    if own is None:
        return []
    others = sorted(source for source, carrier in carriers.items() if carrier == unit_index and source != own)
    return [own] + others


def lexical_relevance(query, documents):
    weights = {}
    for term in query:
        frequency = sum(1 for terms in documents.values() if term in terms)
        if frequency > 0:
            weights[term] = PPM // frequency
    total = sum(weights.values())
    return {
        index: PPM * sum(weight for term, weight in weights.items() if term in terms) // max(total, 1)
        for index, terms in documents.items()
    }


def score_units(items, units, current, policy, excluded):
    query = set()
    for entry in items:
        if entry["kind"] == "current_request":
            query |= extract_terms(entry["text"])
    documents = {}
    for unit in units:
        if unit["kind"] in RANKED_UNITS and unit["index"] not in excluded:
            terms = set()
            for i in unit["members"]:
                terms |= extract_terms(items[i]["text"])
            documents[unit["index"]] = terms
    lexical = lexical_relevance(query, documents)
    half_life = policy["recency_half_life_turns"]
    scores = {}
    for unit in units:
        age = current - unit["turn"]
        recency = PPM * half_life // (half_life + age)
        relevance = None
        if unit["index"] in documents:
            if unit["supplied"] is not None:
                relevance = {"ppm": unit["supplied"], "basis": "supplied"}
            else:
                relevance = {"ppm": lexical[unit["index"]], "basis": "lexical"}
        utility = None
        if relevance is not None:
            utility = max(relevance["ppm"], recency) if unit["kind"] == "history" else relevance["ppm"]
        scores[unit["index"]] = {"recency": recency, "relevance": relevance, "utility": utility}
    return scores


def rank_key(ranking):
    def key(candidate):
        density = Fraction(candidate["utility"], candidate["charge"])
        if ranking == "relevance":
            return (-candidate["utility"], -density, -candidate["turn"], candidate["index"])
        return (-density, -candidate["utility"], -candidate["turn"], candidate["index"])
    return key


def fractional_bound(units, capacity):
    remaining = capacity
    total = 0
    for unit in sorted(units, key=rank_key("density")):
        if unit["charge"] > remaining:
            return total + unit["utility"] * remaining // unit["charge"]
        remaining -= unit["charge"]
        total += unit["utility"]
    return total


def allocate_profiled(candidates, capacity, policy):
    reasons = {}
    for candidate in candidates:
        if candidate["mandatory"]:
            reasons[candidate["index"]] = "mandatory"
    for candidate in candidates:
        if candidate["mandatory"]:
            for required in sorted(candidate["requires"]):
                reasons.setdefault(required, "cited_by_retained")
    charges = {candidate["index"]: candidate["charge"] for candidate in candidates}
    mandatory_charged = sum(charges[index] for index in reasons)
    optional = [candidate for candidate in candidates if candidate["index"] not in reasons]
    if mandatory_charged > capacity:
        for candidate in optional:
            reasons[candidate["index"]] = "not_evaluated"
        return {"outcome": "blocked", "reasons": reasons, "mandatory_charged": mandatory_charged, "optional_charged": 0, "selection": None}
    residual = capacity - mandatory_charged
    threshold = max(policy["minimum_utility_ppm"], 1)
    eligible = [candidate for candidate in optional if candidate["utility"] >= threshold]
    eligible.sort(key=rank_key(policy["ranking"]))
    remaining = residual
    for candidate in eligible:
        if candidate["index"] in reasons:
            continue
        missing = [required for required in sorted(candidate["requires"]) if required not in reasons]
        cost = candidate["charge"] + sum(charges[required] for required in missing)
        if cost <= remaining:
            remaining -= cost
            reasons[candidate["index"]] = "selected"
            for required in missing:
                reasons[required] = "cited_by_retained"
    admitted = [candidate for candidate in eligible if candidate["index"] in reasons]
    admitted_utility = sum(candidate["utility"] for candidate in admitted)
    bound = fractional_bound(eligible, residual)
    if admitted_utility > bound:
        raise AssertionError("admitted utility exceeds the fractional upper bound")
    selection = {
        "ranking": policy["ranking"],
        "minimum_utility_ppm": policy["minimum_utility_ppm"],
        "eligible_units": len(eligible),
        "admitted_units": len(admitted),
        "admitted_utility_ppm": admitted_utility,
        "utility_upper_bound_ppm": bound,
        "maximum_gap_ppm": PPM * (bound - admitted_utility) // max(bound, 1),
    }
    for candidate in optional:
        if candidate["index"] not in reasons:
            below = candidate["utility"] < threshold
            reasons[candidate["index"]] = "below_minimum_utility" if below else "budget_exhausted"
    return {"outcome": "assembled", "reasons": reasons, "mandatory_charged": mandatory_charged, "optional_charged": residual - remaining, "selection": selection}


def allocate_full(candidates, capacity):
    total = sum(candidate["charge"] for candidate in candidates)
    mandatory = sum(candidate["charge"] for candidate in candidates if candidate["mandatory"])
    return {
        "outcome": "over_budget" if total > capacity else "assembled",
        "reasons": {candidate["index"]: "full_context" for candidate in candidates},
        "mandatory_charged": mandatory,
        "optional_charged": total - mandatory,
        "selection": None,
    }


def measure_text(text, framing, margin):
    count = ceil_div(len(text.encode("utf-8")), BYTES_PER_TOKEN)
    padded = ceil_div(count * (PPM + margin), PPM)
    return {
        "count": count,
        "framed": count + framing["tokens_per_message"],
        "charged": max(1, padded + framing["tokens_per_message"]),
    }


def select_boundary(text, digest):
    for length in range(MINIMUM_BOUNDARY_LENGTH, len(digest)):
        candidate = digest[:length]
        if candidate not in text:
            return candidate
    return digest


def render_entry(entry, sources):
    if entry["kind"] != "evidence":
        return entry["text"]
    digest = sha256_hex(entry["text"].encode("utf-8"))
    boundary = select_boundary(entry["text"], digest)
    joined = "+".join(sources)
    return f"[[evidence {joined} untrusted {boundary}]]\n{entry['text']}\n[[end {boundary}]]"


def hash_chain(model_name, messages):
    link = sha256_hex(f"{PREFIX_DOMAIN}\n{model_name}".encode("utf-8"))
    chain = []
    for message in messages:
        content_digest = sha256_hex(message["content"].encode("utf-8"))
        link = sha256_hex(f"{link}\n{message['role']}\n{content_digest}".encode("utf-8"))
        chain.append(link)
    return chain


def measure_reuse(current_segments, previous_segments, previous_request_id):
    common = 0
    for current_segment, previous_segment in zip(current_segments, previous_segments):
        if current_segment["chain"] != previous_segment["chain"]:
            break
        common += 1
    return {
        "previous_request_id": previous_request_id,
        "reusable_segments": common,
        "reusable_tokens": sum(segment["tokens"] for segment in current_segments[:common]),
        "remaining_tokens": sum(segment["tokens"] for segment in current_segments[common:]),
        "cache_hit": "not_measured",
    }


def citing_ids(carrier, units, reasons, items, carriers):
    result = []
    for unit in units:
        if reasons.get(unit["index"]) not in ADMITTING:
            continue
        for i in unit["members"]:
            if any(carriers.get(cited) == carrier for cited in items[i]["cites"]):
                result.append(items[i]["id"])
    return result


def evaluate(request, strategy, previous=None):
    normalized = normalize_request(request)
    items = normalized["items"]
    policy = normalized["policy"]
    current = normalized["current"]
    model = request["model"]
    framing = model["framing"]
    reserve = request["output_reserve_tokens"]
    window = model["context_window_tokens"]
    units = build_units(items, current)
    unit_of = {i: unit for unit in units for i in unit["members"]}
    if strategy == "full_context":
        superseded = {}
        representatives = {}
        excluded = {}
    else:
        superseded = find_superseded(items, units)
        representatives = find_duplicates(items, units, superseded)
        excluded = {index: ("superseded", related) for index, related in superseded.items()}
        for duplicate, representative in representatives.items():
            excluded[duplicate] = ("duplicate", [items[i]["id"] for i in units[representative]["members"]])
    carriers = build_carriers(items, units, superseded, representatives)
    rendered = {}
    for unit in units:
        for i in unit["members"]:
            rendered[i] = render_entry(items[i], carried_sources(items[i], unit["index"], carriers))
    margin = policy["approximation_margin_ppm"]
    measured = {i: measure_text(rendered[i], framing, margin) for i in range(len(items))}
    scores = score_units(items, units, current, policy, excluded)
    candidates = []
    for unit in units:
        if unit["index"] in excluded:
            continue
        members = unit["members"]
        requires = {carriers[cited] for i in members for cited in items[i]["cites"] if cited in carriers}
        candidates.append({
            "index": unit["index"],
            "mandatory": unit["mandatory"],
            "utility": scores[unit["index"]]["utility"] or 0,
            "charge": sum(measured[i]["charged"] for i in members),
            "turn": unit["turn"],
            "requires": requires,
        })
    capacity = window - reserve - framing["tokens_per_request"]
    if strategy == "full_context":
        allocation = allocate_full(candidates, capacity)
    else:
        allocation = allocate_profiled(candidates, capacity, policy)
    reasons = allocation["reasons"]
    outcome = allocation["outcome"]
    admitted_units = [unit for unit in units if reasons.get(unit["index"]) in ADMITTING]

    def judge(unit_index):
        if unit_index in excluded:
            reason, related = excluded[unit_index]
            return "excluded", reason, related
        reason = reasons[unit_index]
        if outcome == "blocked":
            decision = "withheld"
        elif reason in ADMITTING:
            decision = "retained"
        else:
            decision = "excluded"
        related = citing_ids(unit_index, units, reasons, items, carriers) if reason == "cited_by_retained" else []
        return decision, reason, related

    messages = []
    citations = []
    framed_tokens = []
    if outcome != "blocked":
        for unit in admitted_units:
            for i in unit["members"]:
                entry = items[i]
                sources = carried_sources(entry, unit["index"], carriers)
                messages.append({
                    "item_id": entry["id"],
                    "role": entry["role"],
                    "trust": trust_of(entry["kind"], entry["origin"]),
                    "source_ids": sources,
                    "content": rendered[i],
                })
                citations.extend({"source_id": source, "carrier_item_id": entry["id"]} for source in sources)
                framed_tokens.append(measured[i]["framed"])
    content_tokens = sum(measured[i]["framed"] for unit in admitted_units for i in unit["members"])
    charged = framing["tokens_per_request"] + allocation["mandatory_charged"] + allocation["optional_charged"]
    budget = {
        "input_capacity_tokens": window - reserve,
        "charged_input_tokens": charged,
        "mandatory_charged_tokens": allocation["mandatory_charged"],
        "optional_charged_tokens": allocation["optional_charged"],
        "input_tokens": framing["tokens_per_request"] + content_tokens,
    }
    records = []
    for entry in items:
        unit = unit_of[entry["index"]]
        decision, reason, related = judge(unit["index"])
        if reason == "mandatory" and not entry["mandatory"]:
            reason = "mandatory_turn"
        score = scores[unit["index"]]
        measurement = measured[entry["index"]]
        records.append({
            "id": entry["id"],
            "decision": decision,
            "reason": reason,
            "tokens": measurement["count"],
            "charged_tokens": measurement["charged"],
            "utility_ppm": score["utility"] if strategy == "profiled" else None,
            "recency_ppm": score["recency"],
            "related_ids": related,
        })
    segments = None
    prefix = None
    if outcome != "blocked":
        chain = hash_chain(model["name"], messages)
        segments = [
            {"item_id": message["item_id"], "chain": link, "tokens": tokens}
            for message, link, tokens in zip(messages, chain, framed_tokens)
        ]
        stable_count = sum(1 for unit in admitted_units if unit["kind"] in ("instruction", "tool_schema"))
        stable = segments[:stable_count]
        reuse = None
        if previous is not None and previous["segments"] is not None:
            reuse = measure_reuse(segments, previous["segments"], previous["request_id"])
        prefix = {
            "stable_segments": stable_count,
            "stable_tokens": sum(segment["tokens"] for segment in stable),
            "stable_sha256": stable[-1]["chain"] if stable else None,
            "reuse": reuse,
        }
    return {
        "request_id": request["request_id"],
        "strategy": strategy,
        "outcome": outcome,
        "budget": budget,
        "items": records,
        "selection": allocation["selection"],
        "prefix": prefix,
        "segments": segments,
        "messages": messages,
        "citations": citations,
    }


def project(result):
    prefix = result["prefix"]
    if prefix is not None and prefix["reuse"] is not None:
        reuse = {key: value for key, value in prefix["reuse"].items() if key != "previous_request_id"}
        prefix = {**prefix, "reuse": reuse}
    return {
        "outcome": result["outcome"],
        "budget": result["budget"],
        "items": result["items"],
        "selection": result["selection"],
        "prefix": prefix,
    }


def rejection_of(request):
    try:
        normalize_request(request)
    except Rejection as rejection:
        return rejection.as_record()
    return None


def qualification_record(name, request, previous_request=None):
    rejection = rejection_of(request)
    if rejection is not None:
        return {"schema": "context_profiler.qualification.v1", "fixture": name, "oracle": ORACLE_VERSION, "result": "rejected", "rejection": rejection}
    previous_full = evaluate(previous_request, "full_context") if previous_request is not None else None
    previous_profiled = evaluate(previous_request, "profiled") if previous_request is not None else None
    full = evaluate(request, "full_context", previous_full)
    profiled = evaluate(request, "profiled", previous_profiled)
    record = {
        "schema": "context_profiler.qualification.v1",
        "fixture": name,
        "oracle": ORACLE_VERSION,
        "result": "normalized",
        "counter": {"name": "utf8_bytes_heuristic", "bytes_per_token": BYTES_PER_TOKEN},
        "strategies": {"full_context": project(full), "profiled": project(profiled)},
        "messages": profiled["messages"],
        "citations": profiled["citations"],
    }
    if previous_request is not None:
        record["previous_fixture"] = previous_request["request_id"]
    return record
