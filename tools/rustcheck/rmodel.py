import os
from rparser import *
from rtypes import *

EXTERN_TYPES = {
    "std::collections::BTreeMap": "BTreeMap", "std::collections::BTreeSet": "BTreeSet",
    "std::path::Path": "Path", "std::path::PathBuf": "PathBuf", "std::cmp::Reverse": "Reverse", "std::cmp::Ordering": "Ordering",
    "std::num::NonZeroU64": "NonZeroU64", "std::time::Duration": "Duration", "std::process::ExitCode": "ExitCode",
    "std::process::Command": "ProcessCommand", "std::process::Output": "ProcessOutput", "std::io::Error": "IoError",
    "std::net::TcpListener": "TcpListener", "std::net::TcpStream": "TcpStream", "std::io::BufReader": "BufReader",
    "std::thread::JoinHandle": "JoinHandle", "ureq::Agent": "Agent", "ureq::Error": "UreqError", "serde_json::Error": "JsonError",
    "serde_json::Value": "JsonValue", "rusqlite::Connection": "Connection", "rusqlite::Transaction": "Transaction",
    "rusqlite::Error": "SqliteError", "sha2::Sha256": "Sha256",
}
EXTERN_TRAITS = {"rusqlite::OptionalExtension", "sha2::Digest", "serde::Serialize", "serde::Deserialize", "serde::de::DeserializeOwned", "std::io::Read", "std::io::Write", "std::io::BufRead",
                 "clap::Parser", "clap::Args", "clap::Subcommand", "clap::ValueEnum", "thiserror::Error"}
EXTERN_FNS = {
    "std::fs::read_to_string": "read_to_string", "std::fs::write": "write", "std::fs::read_dir": "read_dir", "std::fs::create_dir_all": "create_dir_all",
    "std::fs::remove_dir_all": "remove_dir_all", "std::fs::remove_file": "remove_file", "serde_json::from_str": "from_str", "serde_json::to_string": "to_string",
    "serde_json::to_string_pretty": "to_string_pretty", "serde_json::to_value": "to_value", "serde_json::from_value": "from_value", "std::thread::spawn": "spawn", "std::process::id": "process_id",
}
EXTERN_MODS = {"std", "std::fs", "std::collections", "std::path", "std::io", "std::process", "std::thread", "std::net", "std::cmp", "serde_json", "rusqlite", "ureq", "sha2", "serde", "serde::de", "clap", "thiserror", "std::num", "std::time"}
EXTERN_MACROS = {"rusqlite::params", "serde_json::json"}
PRELUDE_TYPES = {"Option", "Result", "Vec", "String", "Box"}
PRELUDE_TRAITS = {"Default", "Clone", "Fn", "FnMut", "FnOnce", "From", "Into", "Iterator", "IntoIterator", "Ord", "PartialOrd", "PartialEq", "Eq", "Copy", "Send", "Sync", "ToOwned", "ToString", "AsRef", "Drop", "Sized", "TryFrom"}
STD_COPY = {"Ordering", "NonZeroU64", "Duration", "ExitCode", "SocketAddr", "ExitStatus"}

class Module:
    def __init__(self, crate, path, file, parent):
        self.crate, self.path, self.file, self.parent = crate, path, file, parent
        self.names, self.vis, self.items, self.children = {}, {}, [], {}
        self.globs = []
        self.used, self.imports = set(), {}
        self.trait_imports = set()
    def __repr__(self): return self.path

class Crate:
    def __init__(self, world, name, root_file, package_root):
        self.world, self.name, self.package_root = world, name, package_root
        self.root = self.load(root_file, name, None, is_root=True)
    def load(self, file, path, parent, is_root=False):
        m = Module(self, path, file, parent)
        node = parse_file(file)
        m.attrs = node.attrs
        self.fill(m, node.items, is_root)
        return m
    def fill(self, m, items, is_root):
        base = os.path.dirname(m.file)
        stem = os.path.basename(m.file)[:-3]
        for it in items:
            if it.k == "Mod":
                sub = f"{m.path}::{it.name}"
                if it.items is None:
                    d = base if is_root or stem == "mod" else os.path.join(base, stem)
                    cand = [os.path.join(d, it.name + ".rs"), os.path.join(d, it.name, "mod.rs")]
                    found = [c for c in cand if os.path.exists(c)]
                    if len(found) != 1: raise RustError(f"{m.file}:{it.line}: module file for {it.name}: {found}")
                    child = self.load(found[0], sub, m)
                else:
                    child = Module(self, sub, m.file, m)
                    self.fill(child, it.items, False)
                m.children[it.name] = child
                self.define(m, it.name, ("mod", child), it.vis, it.line)
            else:
                m.items.append(it)
                key = f"{m.path}::{getattr(it, 'name', '')}"
                if it.k in ("Struct", "Enum"):
                    it.key, it.module = key, m
                    self.world.adts[key] = it
                    self.define(m, it.name, ("adt", key), it.vis, it.line)
                elif it.k == "Alias":
                    it.key, it.module = key, m
                    self.define(m, it.name, ("alias", it), it.vis, it.line)
                elif it.k == "Trait":
                    it.key, it.module = key, m
                    self.world.traits[key] = it
                    self.define(m, it.name, ("trait", key), it.vis, it.line)
                elif it.k == "Fn":
                    it.key, it.module = key, m
                    self.define(m, it.name, ("fn", it), it.vis, it.line)
                elif it.k == "Const":
                    it.key, it.module = key, m
                    self.define(m, it.name, ("const", it), it.vis, it.line)
    def define(self, m, name, ent, vis, line):
        ns = "type" if ent[0] in ("adt", "alias", "trait", "mod") else "value"
        if (ns, name) in m.names: raise RustError(f"{m.file}:{line}: duplicate definition {name}")
        m.names[(ns, name)] = ent
        m.vis[(ns, name)] = vis

class World:
    def __init__(self):
        self.adts, self.traits, self.crates, self.errors, self.warnings = {}, {}, {}, [], []
    def add_crate(self, name, root_file, package_root):
        c = Crate(self, name, root_file, package_root)
        self.crates[name] = c
        self.resolve_uses(c.root)
        return c
    def error(self, m, line, msg):
        self.errors.append(f"{os.path.relpath(m.file)}:{line}: error: {msg}")
    def warn(self, m, line, msg):
        self.warnings.append(f"{os.path.relpath(m.file)}:{line}: warning: {msg}")

    def modules(self, m):
        yield m
        for c in m.children.values(): yield from self.modules(c)

    def resolve_uses(self, root):
        pending = []
        for m in self.modules(root):
            for it in m.items:
                if it.k == "Use": self.flatten(m, it, it.tree, [], pending)
        for _ in range(10):
            left = [p for p in pending if not self.apply_use(*p)]
            if not left: return
            if len(left) == len(pending):
                for m, it, path, alias, glob in left: self.error(m, it.line, f"unresolved import {'::'.join(path)}")
                return
            pending = left
    def flatten(self, m, it, tree, prefix, out):
        path = prefix + tree.path
        if tree.k == "UseGroup":
            for s in tree.subs: self.flatten(m, it, s, path, out)
        elif tree.k == "UseGlob": out.append((m, it, path, None, True))
        else:
            if path[-1] == "self": path = path[:-1]
            out.append((m, it, path, tree.alias, False))
    def apply_use(self, m, it, path, alias, glob):
        if glob:
            ent = self.lookup_path(m, path, it.line, quiet=True, ns="type")
            if not ent: return False
            if ent[0] == "adt":
                enum = self.adts[ent[1]]
                for v in enum.variants: m.names[("value", v.name)] = ("variant", ent[1], v.name); m.vis[("value", v.name)] = it.vis
                return True
            if ent[0] != "mod": return False
            m.globs.append((ent[1], it.vis)); return True
        name = alias or path[-1]
        found = False
        for ns in ("type", "value"):
            ent = self.lookup_path(m, path, it.line, quiet=True, ns=ns)
            if ent:
                found = True
                m.names[(ns, name)] = ent
                m.vis[(ns, name)] = it.vis
                m.imports.setdefault(name, (it.line, it.vis, ent))
                if ent[0] in ("trait", "xtrait"): m.trait_imports.add(ent[1])
        return found

    def visible(self, vis, owner, m):
        if vis in ("pub", "crate"): return vis == "pub" or owner.crate is m.crate
        x = m
        while x:
            if x is owner: return True
            x = x.parent
        return False
    def in_module(self, owner, name, ns, seen=None):
        seen = seen or set()
        if id(owner) in seen: return None
        seen.add(id(owner))
        if (ns, name) in owner.names: return owner.names[(ns, name)], owner.vis[(ns, name)], owner
        for g, gvis in owner.globs:
            r = self.in_module(g, name, ns, seen)
            if r and self.visible(r[1], r[2], owner):
                return r[0], gvis, owner
        return None
    def extern(self, path, ns):
        p = "::".join(path)
        if ns == "type":
            if p in EXTERN_TYPES: return ("std", EXTERN_TYPES[p])
            if p in EXTERN_TRAITS: return ("xtrait", p)
            if p in EXTERN_MODS: return ("xmod", p)
        else:
            if p in EXTERN_FNS: return ("xfn", EXTERN_FNS[p])
            if p in EXTERN_MACROS: return ("xmacro", p)
        return None
    def lookup_path(self, m, path, line, quiet=False, ns="type", mark=False):
        head, rest = path[0], path[1:]
        cur = None
        if head == "crate": cur = ("mod", m.crate.root)
        elif head == "self": cur = ("mod", m)
        elif head == "super": cur = ("mod", m.parent)
        else:
            r = self.in_module(m, head, "type" if rest else ns)
            if r:
                cur = r[0]
                m.used.add(head)
            elif head in self.crates: cur = ("mod", self.crates[head].root)
            elif self.extern([head], "type"): cur = self.extern([head], "type")
            elif not rest and ns == "type" and head in PRELUDE_TYPES: return ("std", head)
            elif not rest and ns == "type" and head in PRELUDE_TRAITS: return ("xtrait", head)
            elif rest and head in PRELUDE_TYPES: cur = ("std", head)
            elif not rest and ns == "type" and head in PRIMS: return ("prim", head)
            elif rest and head in PRIMS: cur = ("prim", head)
        if cur is None: return None
        for i, seg in enumerate(rest):
            last = i == len(rest) - 1
            want = ns if last else "type"
            if cur[0] == "mod":
                r = self.in_module(cur[1], seg, want)
                if not r: return None
                if not self.visible(r[1], r[2], m):
                    if not quiet: self.error(m, line, f"`{seg}` is private in {cur[1].path}")
                    return None
                cur = r[0]
            elif cur[0] == "xmod":
                cur = self.extern(cur[1].split("::") + [seg], want)
                if cur is None: return None
            elif cur[0] == "adt" and last and ns == "value":
                d = self.adts[cur[1]]
                if d.k == "Enum" and any(v.name == seg for v in d.variants): return ("variant", cur[1], seg)
                return ("assoc", cur, seg)
            elif cur[0] in ("std", "prim", "alias") and last and ns == "value": return ("assoc", cur, seg)
            else: return None
        return cur
