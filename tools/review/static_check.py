import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "rustcheck"))
from rparser import RustError, lex

SRC = ROOT / "src"
TESTS = ROOT / "tests"
PUB_KINDS = {"struct", "enum", "fn", "const", "static", "type", "trait", "mod", "union"}
METHOD_TRAITS = {"Read", "Write", "BufRead", "Digest", "OptionalExtension", "Borrow", "FromStr", "TokenCounter"}
EXTERNAL_TYPES = {
    "BTreeMap", "BTreeSet", "Reverse", "Ordering", "Path", "PathBuf", "Duration", "NonZeroU64",
    "ExitCode", "Agent", "Connection", "Transaction", "Sha256", "Serialize", "Deserialize",
    "DeserializeOwned", "BufReader", "TcpListener", "TcpStream", "JoinHandle", "Parser", "Args",
    "Subcommand", "ValueEnum", "Command", "HashMap", "HashSet", "Value", "Output",
}
EXTERNAL_MACROS = {"params", "json"}
POLICY_IDENTS = {
    "HashMap": "hash-ordered collection", "HashSet": "hash-ordered collection",
    "f32": "floating point", "f64": "floating point", "unsafe": "unsafe keyword",
    "todo": "placeholder macro", "unimplemented": "placeholder macro", "dbg": "debug macro",
    "println": "stdout macro", "eprintln": "stderr macro",
}
cache = {}


def tokens_of(path):
    return lex(path.read_text(encoding="utf-8"), path.relative_to(ROOT).as_posix())


def is_punct(token, text):
    return token.kind == "punct" and token.text == text


def use_spans(tokens):
    spans, index = [], 0
    while index < len(tokens):
        if tokens[index].kind == "ident" and tokens[index].text == "use":
            end, depth = index + 1, 0
            while tokens[end].kind != "eof":
                token = tokens[end]
                if is_punct(token, "{"):
                    depth += 1
                elif is_punct(token, "}"):
                    depth -= 1
                elif is_punct(token, ";") and depth == 0:
                    break
                end += 1
            spans.append((index, end))
            index = end + 1
        else:
            index += 1
    return spans


def parse_use(tokens, start):
    entries = []

    def tree(position, prefix):
        path = list(prefix)
        token = tokens[position]
        if is_punct(token, "{"):
            position += 1
            while not is_punct(tokens[position], "}"):
                position = tree(position, path)
                if is_punct(tokens[position], ","):
                    position += 1
            return position + 1
        if is_punct(token, "*"):
            entries.append((tuple(path), None, True))
            return position + 1
        if is_punct(token, "::"):
            return tree(position + 1, path)
        if token.kind != "ident":
            raise ValueError(f"unexpected {token.text!r} on line {token.line}")
        path.append(token.text)
        position += 1
        if is_punct(tokens[position], "::"):
            return tree(position + 1, path)
        alias = None
        if tokens[position].kind == "ident" and tokens[position].text == "as":
            alias = tokens[position + 1].text
            position += 2
        if path[-1] == "self":
            path.pop()
        entries.append((tuple(path), alias, False))
        return position

    tree(start + 1, [])
    return entries


def child_directory(file):
    return file.parent if file.name in ("lib.rs", "mod.rs") else file.parent / file.stem


def module_file(directory, name):
    for candidate in (directory / f"{name}.rs", directory / name / "mod.rs"):
        if candidate.is_file():
            return candidate
    return None


def walk(directory, names):
    found = None
    for name in names:
        found = module_file(directory, name)
        if found is None:
            return None
        directory = child_directory(found)
    return found


def resolve_module(segments):
    return SRC / "lib.rs" if not segments else walk(SRC, segments)


def resolve_glob(file, segments):
    if segments[0] == "crate":
        return resolve_module(segments[1:])
    if segments[0] == "self" and len(segments) > 1:
        return walk(child_directory(file), segments[1:])
    return None


def super_file(file):
    if file.name == "lib.rs":
        return None
    directory = file.parent.parent if file.name == "mod.rs" else file.parent
    if directory == SRC:
        return SRC / "lib.rs"
    return module_file(directory.parent, directory.name)


def public_names(file):
    key = file.as_posix()
    if key in cache:
        return cache[key]
    cache[key] = set()
    tokens = tokens_of(file)
    names = set()
    for index in range(len(tokens) - 3):
        token = tokens[index]
        if token.kind == "ident" and token.text == "pub" and tokens[index + 1].kind == "ident" and tokens[index + 1].text in PUB_KINDS:
            name_index = index + 3 if tokens[index + 2].text == "fn" else index + 2
            names.add(tokens[name_index].text)
    for start, _ in use_spans(tokens):
        if start > 0 and tokens[start - 1].kind == "ident" and tokens[start - 1].text == "pub":
            for segments, alias, glob in parse_use(tokens, start):
                if glob:
                    target = resolve_glob(file, list(segments))
                    if target is not None:
                        names |= public_names(target)
                elif segments:
                    names.add(alias or segments[-1])
    cache[key] = names
    return names


def check_file(file, crate_names, findings):
    rel = file.relative_to(ROOT).as_posix()
    tokens = tokens_of(file)
    in_use, entries = set(), []
    for start, end in use_spans(tokens):
        in_use.update(range(start, end + 1))
        entries.extend(parse_use(tokens, start))
    imported = {}
    for segments, alias, glob in entries:
        if glob or not segments:
            continue
        name = alias or segments[-1]
        if name in imported:
            findings.append({"file": rel, "kind": "duplicate_import", "name": name})
        imported[name] = segments
    defined = set()
    depth = 0
    for index in range(len(tokens) - 1):
        if is_punct(tokens[index], "{"):
            depth += 1
        elif is_punct(tokens[index], "}"):
            depth -= 1
        if depth == 0 and tokens[index].kind == "ident" and tokens[index].text in PUB_KINDS and index not in in_use and tokens[index + 1].kind == "ident":
            defined.add(tokens[index + 1].text)
    for name in sorted(set(imported) & defined):
        findings.append({"file": rel, "kind": "import_conflicts_with_definition", "name": name})
    counts = {}
    for index, token in enumerate(tokens):
        if token.kind == "ident" and index not in in_use:
            counts[token.text] = counts.get(token.text, 0) + 1
    for name, segments in sorted(imported.items()):
        if name not in METHOD_TRAITS and counts.get(name, 0) == 0:
            findings.append({"file": rel, "kind": "unused_import", "name": name, "path": "::".join(segments)})
    in_attr = set()
    index = 0
    while index < len(tokens) - 1:
        if is_punct(tokens[index], "#") and is_punct(tokens[index + 1], "["):
            depth, end = 0, index + 1
            while tokens[end].kind != "eof":
                if is_punct(tokens[end], "["):
                    depth += 1
                elif is_punct(tokens[end], "]"):
                    depth -= 1
                    if depth == 0:
                        break
                end += 1
            in_attr.update(range(index, end + 1))
            index = end + 1
        else:
            index += 1
    for index, token in enumerate(tokens):
        if token.kind != "ident" or index in in_use:
            continue
        previous = tokens[index - 1] if index > 0 else None
        if previous is not None and previous.kind == "punct" and previous.text in ("::", "."):
            continue
        name = token.text
        if name in imported or name in defined:
            continue
        following = tokens[index + 1]
        if previous is not None and previous.kind == "punct" and previous.text in ("{", ",", "]") and following.kind == "punct" and following.text in (",", "}", "("):
            continue
        if name in EXTERNAL_TYPES or (name in crate_names and name[0].isupper()):
            findings.append({"file": rel, "kind": "unresolved_name", "name": name, "line": token.line})
        elif name in EXTERNAL_MACROS and is_punct(following, "!"):
            findings.append({"file": rel, "kind": "unresolved_macro", "name": name, "line": token.line})
        elif name in crate_names and is_punct(following, "(") and index not in in_attr and not (previous is not None and previous.kind == "ident" and previous.text == "fn"):
            findings.append({"file": rel, "kind": "unresolved_function", "name": name, "line": token.line})
    return entries


def check_paths(file, entries, findings):
    rel = file.relative_to(ROOT).as_posix()
    for segments, _, glob in entries:
        path = "::".join(segments)
        if segments and segments[0] == "super":
            target = super_file(file)
            if target is None:
                findings.append({"file": rel, "kind": "unresolved_super", "path": path})
            elif len(segments) == 2 and not glob and segments[1] not in public_names(target):
                findings.append({"file": rel, "kind": "unresolved_import", "path": path})
            continue
        if not segments or segments[0] not in ("crate", "context_profiler"):
            continue
        body = list(segments[1:])
        if glob:
            if resolve_module(body) is None:
                findings.append({"file": rel, "kind": "unresolved_glob_module", "path": path})
            continue
        if not body:
            continue
        module = resolve_module(body[:-1])
        leaf = body[-1]
        if module is None:
            findings.append({"file": rel, "kind": "unresolved_module", "path": path})
        elif leaf not in public_names(module) and module_file(child_directory(module), leaf) is None:
            findings.append({"file": rel, "kind": "unresolved_import", "path": path})


def check_module_declarations(file, tokens, findings):
    for index in range(len(tokens) - 2):
        if tokens[index].kind == "ident" and tokens[index].text == "mod" and tokens[index + 1].kind == "ident" and is_punct(tokens[index + 2], ";"):
            if module_file(child_directory(file), tokens[index + 1].text) is None:
                findings.append({"file": file.relative_to(ROOT).as_posix(), "kind": "missing_module_file", "name": tokens[index + 1].text})


def main():
    src_files = sorted(SRC.rglob("*.rs"))
    test_files = sorted(TESTS.glob("*.rs"))
    findings, policy, rejected = [], {}, []
    crate_names = set()
    for file in src_files:
        crate_names |= public_names(file)
    for file in src_files + test_files:
        try:
            tokens = tokens_of(file)
        except RustError as error:
            rejected.append(str(error))
            continue
        entries = check_file(file, crate_names, findings)
        check_paths(file, entries, findings)
        check_module_declarations(file, tokens, findings)
        for token in tokens:
            if token.kind == "ident" and token.text in POLICY_IDENTS:
                policy.setdefault(POLICY_IDENTS[token.text], []).append(f"{file.relative_to(ROOT).as_posix()}:{token.line}")
    report = {
        "files_checked": len(src_files) + len(test_files),
        "crate_public_names": len(crate_names),
        "lexer_rejections": rejected,
        "findings": findings,
        "policy_hits": dict(sorted(policy.items())),
    }
    print(json.dumps(report, indent=2))
    return 1 if findings or rejected else 0


if __name__ == "__main__":
    sys.exit(main())
