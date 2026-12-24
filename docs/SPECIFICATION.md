# Context Profiler: Mathematical Specification

Milestone M01.1. Status: `IMPLEMENTED_UNVERIFIED` for the Rust crate; the independent oracle in `tools/oracle/` implements this document and is the reference for qualification.

Labels used for every quantitative claim:

- `[P]` proof, stated below.
- `[N]` numerical verification, by execution on fixtures or generated cases.
- `[E]` empirical observation on seeded synthetic data; not a general result.
- `[I]` inference or design decision.
- `[S]` speculation; not relied on.

## 1. Notation

Context window `W`, output reserve `R`, per-request framing `f_r`, per-message framing `f_m`. Item capacity `Q = W - R - f_r`. Minimum utility `tau` (`minimum_utility_ppm`), eligibility threshold `theta = max(tau, 1)`, recency half-life `h >= 1`, approximation margin `mu`. All utilities and relevance values are integers in parts per million (ppm, scale `10^6`).

Items are indexed by input position `i`. Each item has a kind, role, origin, turn `t_i`, a mandatory flag `m_i` (default true for `system_instruction` and `current_request`, false otherwise), an optional relevance `rho_i` in `[0, 10^6]`, a supersession list, and a citation list.

Units group items. Units are ordered by `(rank, first member position)` with rank: instruction 0, tool schema 1, history 2, evidence 3, current turn 4. A history unit collects all conversation items of one earlier turn; a current-turn unit collects the current request and conversation items of the current turn. Unit index `u` is the position in this order.

## 2. Measurement

The heuristic counter counts `n = ceil(bytes(x) / 4)` for the rendered text `x` (section 7). Because this counter is not an exact model tokenizer, the margin applies:

    p = ceil(n * (10^6 + mu) / 10^6)
    c = max(1, p + f_m)          (charged tokens)
    f̂ = n + f_m                  (framed tokens, used for prefix accounting)

Unit charge `c_u` is the sum of item charges. `[P]` (definition). `[I]` The margin value 150000 ppm is a placeholder, not an error bound; it is not validated by any measurement in M01.1.

## 3. Validation

Validation runs in this order and reports the first violation. Request level: schema identifier, non-empty request id, non-empty model name, window at most `10^9`, `R > 0`, `R + f_r + f_m < W`, policy ranges (`tau <= 10^6`, `margin <= 10^6`, `1 <= h <= 10^6`). Item level, in input order: non-empty id; role allowed for kind; origin allowed for kind and role; required kinds not marked optional; relevance at most `10^6`; no citations on evidence or tool schemas; evidence has a valid source id (non-empty, characters `[A-Za-z0-9._:-]`) and other kinds have none; content non-empty after trimming. Then: exactly one current-request turn; items at or before the current turn; conversation and current-request turns non-decreasing in input order; supersessions name earlier items; ids and source ids unique; citations resolve to a source id in the request.

Role and origin rules: system instructions and tool schemas accept roles `system`, `developer` and origin `operator`; conversation roles map to origins `user->user`, `assistant->model`, `tool->tool`; evidence accepts roles `user`, `tool` and origins `retrieval`, `tool`, `user`; current request accepts role and origin `user`.

Trust: evidence is untrusted. Otherwise origins `operator` and `user` are trusted; `model`, `tool` and `retrieval` are untrusted.

## 4. Compaction

Superseded units. A unit is obsolete when it is not mandatory and every item in it is named by some item's supersession list. An obsolete unit is excluded (reason `superseded`) with related identifiers equal to the sorted union of the superseding items, unless one of its sources is cited by an item in a non-obsolete unit. `[P]` (definition).

Duplicates. Among non-obsolete units, two units are duplicates when their keys are equal, where the key is `(kind, [(role, canonical(text), sorted cites)] over member items)` and `canonical(text)` removes trailing whitespace from each line, joins lines with newlines, and strips leading and trailing newlines. In each duplicate group the representative maximizes `(mandatory, supplied relevance or -1, turn, -index)`. Every non-mandatory non-representative is excluded (reason `duplicate`) with related identifiers equal to the representative's member identifiers in input order. Mandatory members are never excluded.

Carriers. Each source `s` owned by a non-obsolete unit `u` has carrier `rep(u)` if `u` is a duplicate and `u` otherwise. Sources owned by obsolete units have no carrier. `[P]` (definition).

## 5. Relevance and utility

Terms are maximal runs of alphanumeric characters, lower-cased. `Q_terms` is the union of terms of the current-request items. The document set is the set of non-excluded units of kind tool schema, history or evidence, with the terms of their raw item text.

    df(t)    = number of documents containing t
    w(t)     = floor(10^6 / df(t))   if df(t) >= 1, otherwise the term is ignored
    S        = sum of w(t) over the retained terms
    lambda_d = floor(10^6 * sum_{t in d, t in Q_terms} w(t) / max(S, 1))

Supplied relevance overrides lexical relevance for a unit when present (maximum over its items). `[I]`

Recency: `r_u = floor(10^6 * h / (h + a_u))` with `a_u = current - t_u`. `[P]` (definition; `r_u` halves when `a_u = h`).

Utility: `v_u = rho_u`, except history units use `v_u = max(rho_u, r_u)`. Units outside the document set have no utility and count as zero in allocation. Zero-utility optional units are excluded when `tau` is zero, because the eligibility threshold is `theta = max(tau, 1)`. `[I]` (behavior change B1, section 12).

## 6. Allocation

Let `M` be the mandatory units. Forced set `F* = M` together with the carriers of every source cited by a unit in `M`. Forced charge `C_F = sum_{u in F*} c_u`.

Blocked. If `C_F > Q`, the outcome is `blocked`: every optional unit is `not_evaluated`, nothing is assembled, and the selection record is absent. `[P]` (definition).

Otherwise let `R0 = Q - C_F`, let `E = { optional u : v_u >= theta }`, and order `E` by:

- density: `(v/c descending, v descending, turn descending, index ascending)`;
- relevance: `(v descending, v/c descending, turn descending, index ascending)`.

Greedy pass. For each `e` in `E` order: skip if already admitted; let `M_e` be the carriers required by `e` that are not yet admitted; if `c_e + sum_{m in M_e} c_m <= remaining`, admit `e` (reason `selected`), admit each `m in M_e` (reason `cited_by_retained`), and subtract the total. Remaining optional units receive `below_minimum_utility` when `v_u < theta`, otherwise `budget_exhausted`. The outcome is `assembled`.

Full context. Every unit is admitted (reason `full_context`); the outcome is `over_budget` if the total charge exceeds `Q`. `[P]` (definition).

Lemma A. Every admitted eligible unit's own charge is included in the total deducted from `R0`, so `sum_{u in E, admitted} c_u <= R0`. `[P]` (each deduction is at most the remaining residual, which never goes negative; carrier charges are deducted when admitted).

## 7. Rendering

A non-evidence item is rendered as its text. An evidence item is rendered as

    [[evidence S untrusted B]]
    <text>
    [[end B]]

where `S` is the carried source list joined with `+` (own source first, then carried sources in sorted order) and `B` is the shortest prefix of the hexadecimal SHA-256 of the text, of length at least 8, that does not occur in the text; if none exists, `B` is the full digest. `[P]` (definition; collisions with the text are excluded by construction).

## 8. Bound and gap

Fractional bound. Let `UB = floor(L*)` where `L*` is the optimum of the linear relaxation `max sum v_u x_u` subject to `sum c_u x_u <= R0`, `0 <= x_u <= 1`, over `E`. It is computed by the density order: add whole units while they fit, then add `floor(v_b * rem / c_b)` for the first unit `b` that does not fit.

Proposition 1. `UB` is an upper bound on the utility of every selection that is feasible under `R0`. `[P]` The density greedy is an optimal solution of the relaxation (standard exchange argument for fractional knapsack). A feasible integral selection `S` gives `x = 1_S` feasible for the relaxation, so `sum_S v <= L*`. The objective is integer-valued, so `sum_S v <= floor(L*) = UB`.

Proposition 2. The greedy admitted utility `A = sum_{u in E, admitted} v_u` satisfies `A <= UB`. `[P]` Lemma A gives `sum_{u in E, admitted} c_u <= R0`; apply Proposition 1.

Gap. The reported gap is `G = floor(10^6 * (UB - A) / max(UB, 1))`. Let `OPT` be the maximum, over subsets `T` of `E`, of `sum_{u in T*, u in E} v_u`, where `T* = (T union requires(T)) minus F*`, subject to `sum_{u in T*} c_u <= R0`. This is the same feasibility rule the greedy pass enforces. Then `0 <= OPT - A <= UB - A`, so `(OPT - A) / max(UB, 1) <= G / 10^6`. `[P]` `G` is an upper bound on the normalized shortfall; it is not a measurement of how far greedy is from `OPT` when `G > 0`.

Empirical check. On 242 feasible random candidate problems (9 or fewer units, seed 20261225), greedy attained `OPT` in 240 cases. `[E]` This describes the synthetic generator only; it is not a bound on greedy performance in general.

## 9. Prefix analysis

Hash chain over the admitted messages in order:

    link_0 = SHA256("context_profiler.prefix.v1\n" + model_name)
    link_k = SHA256(link_{k-1} + "\n" + role_k + "\n" + SHA256(content_k))

Stable segments are the admitted instruction and tool-schema messages, which precede all others by construction; `stable_tokens` is the sum of `f̂` over them. Reusable segments against a previous request are the length of the longest common prefix of the two chain sequences; reusable tokens and remaining tokens are sums of `f̂`. The receipt always reports `cache_hit = not_measured`. `[P]` (definitions). `[I]` Reuse is a prediction from message identity, not an observed cache hit.

## 10. Invariants checked by tests

I1. When assembled, charged input tokens do not exceed `W - R`.
I2. When assembled, every mandatory item is retained.
I3. Blocked if and only if `C_F > Q`.
I4. No two retained non-mandatory evidence items share role, canonical text and citations.
I5. Admitted messages appear in layer order: instructions, tool schemas, historical conversation, evidence, current turn.
I6. Every citation of a retained item has a citation record.
I7. `0 <= G <= 10^6` and `A <= UB`.
I8. Repeated runs on the same input produce identical receipts.
I9. Full-context outcome is `over_budget` if and only if the total charge exceeds `Q`.

Status: I1 to I9 are checked by the oracle on fixtures and seeded random requests `[N]`, and by Rust tests that have not been executed `[I]`.

## 11. Exactness and claim taxonomy

| Quantity | Status in M01.1 |
|---|---|
| Estimated token count (UTF-8 bytes divided by 4) | Implemented and used for all charges. `[N]` on fixtures. |
| Exact model tokenizer count of isolated segments | Adapter implemented for llama.cpp and vLLM `/tokenize`; wire fields checked against documented formats. Counts are labelled approximate (D2), because isolated-segment totals are not rendered-context counts. No live server run. |
| Server-rendered prompt count | Not implemented. Reported as not measured in every receipt (U1). |
| Potential prefix reuse | Implemented as chain-hash prefix match. `[N]` on fixtures. |
| Observed cache hit | Not measured. Always reported as `not_measured`. |
| Answer quality | Not measured. |
| Inference latency | Not measured. |

## 12. Behavior changes relative to M01

B1. Optional units with zero utility are excluded (`below_minimum_utility`) at the default minimum of zero. Previously they could fill leftover capacity. `[I]` Rationale: the objective is useful information per input token; a zero-utility unit adds tokens without expected utility.

B2. Query terms that occur in no document are ignored when computing lexical weights. Previously they inflated the normalizing total without matching any document, depressing every lexical score. `[I]`

D1. The per-task token-reduction calculation returns no value when the full-context count is zero, instead of dividing by zero. `[I]`

L1. The server counter's parameter string records `scope=isolated_segment`, so receipts distinguish segment counts from rendered-prompt counts. `[I]`

D2. Server isolated-segment counts are labelled `approximate`, not `exact`. Affected: `src/measurement.rs`. Rationale: `exactness` states whether a count matches what the model consumes, and isolated-segment totals do not. The safety margin now applies to them. `[I]`
U1. Receipts list `rendered_context_tokens` among unmeasured metrics. Affected: `src/pipeline.rs`. `[I]`

Each change is reflected in `tools/oracle/context_oracle.py` and in the corresponding Rust source; see `docs/CHANGELOG.md`.
