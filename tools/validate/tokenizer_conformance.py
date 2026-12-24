import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "src" / "measurement.rs").read_text(encoding="utf-8")
FIXTURES = ROOT / "fixtures" / "tokenizer"
DOCUMENTED = {
    "llamacpp_request": ({"content"}, {"add_special", "parse_special", "with_pieces"}),
    "llamacpp_response": ({"tokens"}, set()),
    "llamacpp_models": ({"object", "data"}, set()),
    "vllm_request": ({"prompt"}, {"model", "add_special_tokens"}),
    "vllm_response": ({"count", "max_model_len", "tokens"}, {"token_strs"}),
    "models_entry": ({"id"}, {"object", "owned_by", "created", "architecture", "meta"}),
}
results, failures = [], []


def record(name, ok, detail=""):
    results.append({"check": name, "passed": bool(ok), "detail": str(detail)})
    if not ok:
        failures.append(name)


def block_after(text, anchor):
    start = text.index(anchor)
    open_brace = text.index("{", start)
    depth = 0
    for index in range(open_brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace + 1:index]
    raise ValueError(anchor)


def field_names(block):
    return set(re.findall(r"^\s*(\w+)\s*:", block, flags=re.M))


def field_values(block):
    return {name: value.strip() for name, value in re.findall(r"^\s*(\w+)\s*:\s*([^,\n]+),", block, flags=re.M)}


def check_fixture(name, documented_key):
    payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    required, optional = DOCUMENTED[documented_key]
    keys = set(payload)
    record(f"fixture_{name}_keys_documented", keys <= required | optional, sorted(keys - required - optional))
    record(f"fixture_{name}_required_present", required <= keys, sorted(required - keys))
    return payload


enum_block = block_after(SOURCE, "enum TokenizeRequest")
llama_definition = field_names(block_after(enum_block, "LlamaCpp"))
vllm_definition = field_names(block_after(enum_block, "Vllm"))
body = block_after(SOURCE, "fn tokenize(")
llama_constructor = block_after(body, "TokenizeRequest::LlamaCpp")
vllm_constructor = block_after(body, "TokenizeRequest::Vllm")
llama_values = field_values(llama_constructor)
vllm_values = field_values(vllm_constructor)

record("llamacpp_definition_matches_documented", llama_definition <= DOCUMENTED["llamacpp_request"][0] | DOCUMENTED["llamacpp_request"][1] and {"content"} <= llama_definition, sorted(llama_definition))
record("vllm_definition_matches_documented", vllm_definition <= DOCUMENTED["vllm_request"][0] | DOCUMENTED["vllm_request"][1] and {"prompt"} <= vllm_definition, sorted(vllm_definition))
record("llamacpp_constructor_fields_equal_definition", set(llama_values) == llama_definition, sorted(llama_values))
record("vllm_constructor_fields_equal_definition", set(vllm_values) == vllm_definition, sorted(vllm_values))
record("llamacpp_sends_add_special_false", llama_values.get("add_special") == "false", llama_values.get("add_special"))
record("llamacpp_sends_parse_special_true", llama_values.get("parse_special") == "true", llama_values.get("parse_special"))
record("vllm_sends_add_special_tokens_false", vllm_values.get("add_special_tokens") == "false", vllm_values.get("add_special_tokens"))

tokenize_response = field_names(block_after(SOURCE, "struct TokenizeResponse"))
record("response_reads_only_documented_tokens", tokenize_response == {"tokens"}, sorted(tokenize_response))
served = field_names(block_after(SOURCE, "struct ServedModels"))
entry = field_names(block_after(SOURCE, "struct ServedModel {"))
record("models_reads_data_array", served == {"data"}, sorted(served))
record("models_entry_reads_id", entry == {"id"}, sorted(entry))
record("llamacpp_endpoint_path", '"{base_url}/tokenize"' in SOURCE or "/tokenize\"" in SOURCE)
record("models_endpoint_path", "/v1/models" in SOURCE)

llama_request = check_fixture("llamacpp/tokenize_request.json", "llamacpp_request")
record("llamacpp_fixture_matches_adapter_payload", set(llama_request) == llama_definition
       and llama_request["add_special"] is False and llama_request["parse_special"] is True,
       sorted(llama_request))
vllm_request = check_fixture("vllm/tokenize_request.json", "vllm_request")
record("vllm_fixture_matches_adapter_payload", set(vllm_request) == vllm_definition and vllm_request["add_special_tokens"] is False,
       sorted(vllm_request))
llama_response = check_fixture("llamacpp/tokenize_response.json", "llamacpp_response")
record("llamacpp_response_tokens_are_integers", all(isinstance(t, int) for t in llama_response["tokens"]))
vllm_response = check_fixture("vllm/tokenize_response.json", "vllm_response")
record("vllm_count_equals_token_length", vllm_response["count"] == len(vllm_response["tokens"]), vllm_response["count"])
record("vllm_response_tokens_are_integers", all(isinstance(t, int) for t in vllm_response["tokens"]))
for server in ("llamacpp", "vllm"):
    models = json.loads((FIXTURES / server / "models_response.json").read_text(encoding="utf-8"))
    other = json.loads((FIXTURES / server / "models_other_model.json").read_text(encoding="utf-8"))
    record(f"{server}_models_list_has_id_field", all("id" in item for item in models["data"]))
    record(f"{server}_models_refusal_fixture_excludes_requested_model",
           "fixture-model" not in [item["id"] for item in other["data"]])

summary = {"checks": len(results), "passed": len(results) - len(failures), "failed": failures,
           "live_server_contacted": False, "rust_executed": False,
           "scope": "wire fields, endpoint paths, and fixture conformance against documented formats"}
print(json.dumps({"summary": summary, "results": results}, indent=2))
sys.exit(0 if not failures else 1)
