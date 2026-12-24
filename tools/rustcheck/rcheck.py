import os, sys
from rparser import *
from rtypes import *
from rmodel import *

HERE = os.path.dirname(os.path.abspath(__file__))
TRAIT_GATED = {("Result", "optional"): "rusqlite::OptionalExtension", ("TcpStream", "write_all"): "std::io::Write", ("TcpStream", "flush"): "std::io::Write",
               ("BufReader", "read_line"): "std::io::BufRead", ("BufReader", "read_exact"): "std::io::Read"}
DEREF = {"String": STR, "PathBuf": Adt("Path"), "Transaction": Adt("Connection")}
ALLOBJ = {"Clone", "Debug", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash", "Default"}
STD_TRAITS = {
    "String": ALLOBJ | {"Display", "Serialize", "DeserializeOwned", "FromStr", "ToSql", "FromSql"},
    "PathBuf": ALLOBJ | {"Serialize", "DeserializeOwned", "FromStr"}, "Path": {"Debug", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash"},
    "PathDisplay": {"Display", "Debug"}, "Ordering": {"Clone", "Copy", "Debug", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash"},
    "NonZeroU64": {"Clone", "Copy", "Debug", "Display", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash", "FromStr", "Serialize", "DeserializeOwned"},
    "Duration": ALLOBJ | {"Copy"}, "IoError": {"Debug", "Display", "Error"}, "JsonError": {"Debug", "Display", "Error"},
    "SqliteError": {"Debug", "Display", "Error", "PartialEq"}, "UreqError": {"Debug", "Display", "Error"}, "TryFromIntError": {"Debug", "Display", "Error", "Clone", "PartialEq", "Eq", "Copy"},
    "ParseIntError": {"Debug", "Display", "Error", "Clone", "PartialEq", "Eq"}, "FromUtf8Error": {"Debug", "Display", "Error"},
    "ExitCode": {"Debug", "Clone", "Copy"}, "Connection": {"Debug"}, "Agent": {"Clone", "Debug"}, "TcpListener": {"Debug"}, "TcpStream": {"Debug"},
    "JsonValue": {"Clone", "Debug", "Display", "PartialEq", "Eq", "Default", "Serialize", "DeserializeOwned", "Hash"}, "OsStr": {"Debug", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash"},
    "ProcessOutput": {"Clone", "Debug", "PartialEq", "Eq"}, "ExitStatus": {"Clone", "Copy", "Debug", "Display", "PartialEq", "Eq"}, "SocketAddr": {"Clone", "Copy", "Debug", "Display", "PartialEq", "Eq"},
    "DirEntry": {"Debug"}, "DigestOutput": {"Clone", "Debug", "PartialEq", "Eq"}, "Cow": {"Clone", "Debug", "Display", "PartialEq", "Eq"}, "ProcessCommand": {"Debug"}, "Proxy": {"Clone", "Debug"},
    "Row": set(), "PanicPayload": {"Debug"},
}
STRUCTURAL = {"Vec": ALLOBJ | {"Serialize", "DeserializeOwned"}, "Option": ALLOBJ | {"Copy", "Serialize", "DeserializeOwned", "ToSql", "FromSql"}, "BTreeMap": ALLOBJ | {"Serialize", "DeserializeOwned"},
              "BTreeSet": ALLOBJ | {"Serialize", "DeserializeOwned"}, "Reverse": ALLOBJ | {"Copy"}, "Box": ALLOBJ | {"Display", "Serialize", "DeserializeOwned", "Error"}, "Result": {"Clone", "Copy", "Debug", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash"},
              "Iter": {"Clone", "Debug"}, "Range": {"Clone", "Debug", "PartialEq", "Eq"}}
ALWAYS_DEFAULT = {"Vec", "Option", "BTreeMap", "BTreeSet"}
STD_FIELDS = {"ProcessOutput": {"status": Adt("ExitStatus"), "stdout": Adt("Vec", [U8]), "stderr": Adt("Vec", [U8])}}
STD_CONSTS = {("ExitCode", "SUCCESS"): Adt("ExitCode"), ("ExitCode", "FAILURE"): Adt("ExitCode"), ("Ordering", "Less"): Adt("Ordering"), ("Ordering", "Equal"): Adt("Ordering"), ("Ordering", "Greater"): Adt("Ordering"), ("u64", "MAX"): U64, ("i64", "MAX"): I64}

class Sig:
    def __init__(self, name, generics, bounds, self_kind, self_ty, params, ret, node=None, module=None, impl_generics=()):
        self.name, self.generics, self.bounds, self.self_kind, self.self_ty = name, generics, bounds, self_kind, self_ty
        self.params, self.ret, self.node, self.module, self.impl_generics = params, ret, node, module, list(impl_generics)

class Local:
    def __init__(self, name, ty, mut, line):
        self.name, self.ty, self.mut, self.line = name, ty, mut, line
        self.used = self.mutated = False
        self.inited = True
    def __repr__(self): return f"local {self.name}"

class CheckError(Exception):
    pass

class Checker:
    def __init__(self, world):
        self.w = world
        self.u = Unifier()
        self.stubs = {}
        self.stub_fns = {}
        self.inherent = {}
        self.trait_impls = {}
        self.trait_methods = {}
        self.from_impls = {}
        self.derives = {}
        self.sigs = {}
        self.fn_order = []
        self.load_stubs()

    def load_stubs(self):
        f = parse_file(os.path.join(HERE, "stubs.rs"))
        for it in f.items:
            if it.k == "Mod":
                for fn in it.items: self.stub_fns[fn.name] = self.stub_sig(fn, [], None)
                continue
            gens = [g.name for g in it.generics if g.k == "TypeParam"]
            sty = self.stub_ty(it.ty, gens)
            head = self.head(sty)
            for fn in it.fns:
                fn.generics = [g for g in fn.generics]
                self.stubs.setdefault((head, fn.name), []).append(self.stub_sig(fn, gens, sty))
    def head(self, t):
        t = res(t)
        if isinstance(t, Adt): return t.name
        if isinstance(t, Prim): return t.name
        if isinstance(t, SliceT): return "[]"
        return None
    def stub_sig(self, fn, igens, sty):
        gens = [g.name for g in fn.generics if g.k == "TypeParam"]
        allg = igens + gens
        bounds = []
        for ty, bs in fn.where:
            for b in bs:
                seg = b.segs[-1]
                bounds.append((self.stub_ty(ty, allg), seg.name, self.stub_ty(seg.args[0], allg) if seg.args else None))
        params = [self.stub_ty(p.ty, allg) for p in fn.params]
        return Sig(fn.name, gens, bounds, fn.self_kind, sty, params, self.stub_ty(fn.ret, allg) if fn.ret else UNIT, impl_generics=igens)
    def stub_ty(self, t, gens):
        if t.k == "TRef": return RefT(t.mut, self.stub_ty(t.ty, gens))
        if t.k == "TSlice": return SliceT(self.stub_ty(t.ty, gens))
        if t.k == "TTuple": return TupleT([self.stub_ty(x, gens) for x in t.items])
        if t.k == "TPath":
            s = t.segs[-1]
            if s.fn_sig is not None: return FnT([self.stub_ty(x, gens) for x in s.fn_sig[0]], self.stub_ty(s.fn_sig[1], gens) if s.fn_sig[1] else UNIT)
            if s.name in gens: return ParamT(s.name)
            if s.name in PRIMS: return PRIMS[s.name]
            args = [self.stub_ty(x, gens) for x in s.args]
            if s.name in ("IterItem", "DerefTarget", "ParseError"): return ProjT(s.name, args[0])
            return Adt(s.name, args)
        raise RustError(f"stub type {t}")

    def lower(self, t, m, gens=(), selfty=None, infer=None):
        w = self.w
        if t is None: return UNIT
        k = t.k
        if k == "TRef": return RefT(t.mut, self.lower(t.ty, m, gens, selfty, infer))
        if k == "TSlice": return SliceT(self.lower(t.ty, m, gens, selfty, infer))
        if k == "TArray": return ArrayT(self.lower(t.ty, m, gens, selfty, infer), t.size.value if t.size.k == "Lit" else None)
        if k == "TTuple": return TupleT([self.lower(x, m, gens, selfty, infer) for x in t.items])
        if k == "TNever": return NEVER
        if k == "TInfer":
            if infer is None: w.error(m, t.line, "`_` not allowed in signatures"); return NEVER
            return infer()
        if k == "TDyn": 
            b = [x for x in t.bounds if x.k == "TPath"][0]
            ent = w.lookup_path(m, [s.name for s in b.segs], t.line)
            if not ent or ent[0] != "trait": w.error(m, t.line, f"unknown trait {b.segs[-1].name}"); return NEVER
            return DynT(ent[1])
        if k == "TPath":
            names = [s.name for s in t.segs]
            seg = t.segs[-1]
            if names == ["Self"]:
                if selfty is None: w.error(m, t.line, "Self outside impl")
                return selfty
            if len(names) == 1 and names[0] in gens: return ParamT(names[0])
            args = [self.lower(a, m, gens, selfty, infer) for a in seg.args if a.k != "TLifetime"]
            nlife = sum(a.k == "TLifetime" for a in seg.args)
            ent = w.lookup_path(m, names, t.line)
            if ent is None: w.error(m, t.line, f"cannot find type `{'::'.join(names)}`"); return NEVER
            if ent[0] == "prim": return PRIMS[ent[1]]
            if ent[0] == "std":
                n = ent[1]
                arity = {"Vec": 1, "Option": 1, "Result": 2, "Box": 1, "BTreeMap": 2, "BTreeSet": 1, "Reverse": 1, "BufReader": 1, "JoinHandle": 1}.get(n, 0)
                if len(args) != arity:
                    if infer and not args: args = [infer() for _ in range(arity)]
                    else: w.error(m, t.line, f"type {n} expects {arity} generic args, got {len(args)}")
                if n in ("BTreeMap", "BTreeSet") and not has_var(args[0]) and not self.implements(args[0], "Ord"): w.error(m, t.line, f"{args[0]!r} does not implement Ord")
                return Adt(n, args)
            if ent[0] == "adt":
                d = w.adts[ent[1]]
                tps = [g for g in d.generics if g.k == "TypeParam"]
                lps = [g for g in d.generics if g.k == "LifetimeParam"]
                if nlife and nlife != len(lps): w.error(m, t.line, f"wrong lifetime count for {d.name}")
                if len(args) != len(tps): w.error(m, t.line, f"wrong generic count for {d.name}")
                return Adt(ent[1], args)
            if ent[0] == "alias": return self.lower(ent[1].ty, ent[1].module, (), None)
            w.error(m, t.line, f"`{'::'.join(names)}` is not a type ({ent[0]})"); return NEVER
        if k == "TImpl":
            w.error(m, t.line, "impl Trait unsupported by checker"); return NEVER
        raise RustError(f"type {t}")

    def lifetimes_needed(self, t):
        if t is None: return 0
        if t.k == "TRef": return (1 if t.lifetime is None else 0) + self.lifetimes_needed(t.ty)
        if t.k in ("TSlice", "TArray"): return self.lifetimes_needed(t.ty)
        if t.k == "TTuple": return sum(map(self.lifetimes_needed, t.items))
        if t.k == "TPath": return sum(self.lifetimes_needed(a) for s in t.segs for a in s.args if a.k not in ("TLifetime",)) + sum(1 for s in t.segs for a in s.args if a.k == "TLifetime" and a.name == "'_") 
        return 0
    def explicit_lifetimes(self, t, out):
        if t is None: return
        if t.k == "TRef":
            if t.lifetime: out.add(t.lifetime)
            self.explicit_lifetimes(t.ty, out)
        elif t.k in ("TSlice", "TArray"): self.explicit_lifetimes(t.ty, out)
        elif t.k == "TTuple":
            for x in t.items: self.explicit_lifetimes(x, out)
        elif t.k == "TPath":
            for s in t.segs:
                for a in s.args:
                    if a.k == "TLifetime": out.add(a.name)
                    else: self.explicit_lifetimes(a, out)

    def collect(self, crate):
        w = self.w
        mods = list(w.modules(crate.root))
        for m in mods:
            for it in m.items:
                if it.k in ("Struct", "Enum"): self.collect_adt(m, it)
        for m in mods:
            for it in m.items:
                if it.k == "Impl": self.collect_impl(m, it)
                elif it.k == "Trait":
                    for fn in it.fns: fn.sig = self.fn_sig(fn, m, [], ParamT("Self"))
                    it.methods = {f.name: f for f in it.fns}
        for m in mods:
            for it in m.items:
                if it.k == "Fn":
                    it.sig = self.fn_sig(it, m, [], None)
                    self.fn_order.append((m, it, None))
                elif it.k == "Const": it.lowered = self.lower(it.ty, m)
        for m in mods:
            for it in m.items:
                if it.k in ("Struct", "Enum"): self.check_derives(m, it)

    def attr_list(self, attrs, name):
        out = []
        for a in attrs:
            if a.name == name and a.kind == "list": out += a.value
        return out
    def collect_adt(self, m, it):
        ds = set()
        for n, kind, v in self.attr_list(it.attrs, "derive"):
            short = n.split("::")[-1]
            ds.add(short)
            if "::" in n:
                if n != "thiserror::Error": self.w.error(m, it.line, f"unknown derive {n}")
            elif short in ("Serialize", "Deserialize", "Parser", "Args", "Subcommand", "ValueEnum"):
                ent = self.w.lookup_path(m, [short], it.line)
                if not ent or ent[0] != "xtrait": self.w.error(m, it.line, f"derive {short} is not imported")
            elif short not in ("Debug", "Clone", "Copy", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash", "Default"): self.w.error(m, it.line, f"unknown derive {short}")
        if "Error" in ds: ds.add("Display")
        if "Deserialize" in ds: ds.add("DeserializeOwned")
        self.derives[it.key] = ds
        it.tparams = [g.name for g in it.generics if g.k == "TypeParam"]
        lps = {g.name for g in it.generics if g.k == "LifetimeParam"}
        groups = [it.fields] if it.k == "Struct" else [v.fields for v in it.variants]
        for fs in groups:
            for f in fs:
                f.lowered = self.lower(f.ty, m, it.tparams, Adt(it.key, [ParamT(g) for g in it.tparams]))
                if self.lifetimes_needed(f.ty): self.w.error(m, f.line, f"missing lifetime specifier in field {f.name}")
                used = set(); self.explicit_lifetimes(f.ty, used)
                for lt in used - lps - {"'static"}: self.w.error(m, f.line, f"undeclared lifetime {lt}")
        if it.k == "Enum":
            for v in it.variants:
                for a in v.attrs:
                    if a.name == "error": self.check_error_format(m, v, a)
                for f in v.fields:
                    for a in f.attrs:
                        if a.name == "from": self.from_impls.setdefault(it.key, []).append((f.lowered, v.name))
            if "Error" in ds:
                for v in it.variants:
                    if not any(a.name == "error" for a in v.attrs): self.w.error(m, v.line, f"variant {v.name} lacks #[error]")
                    src = [f for f in v.fields if f.name == "source" or any(a.name in ("from", "source") for a in f.attrs)]
                    for f in src:
                        self.pending_error_sources = getattr(self, "pending_error_sources", []) + [(m, f)]
    def check_error_format(self, m, v, a):
        fmt = a.value[0][0]
        names = {f.name: f for f in v.fields}
        for name, spec in parse_format(fmt):
            if name == "": self.w.error(m, v.line, "positional {} in #[error]"); continue
            if name not in names: self.w.error(m, v.line, f"#[error] references unknown field {name}"); continue
            trait = "Debug" if spec.endswith("?") else "Display"
            self.pending_formats = getattr(self, "pending_formats", []) + [(m, v.line, names[name], trait)]
    def check_derives(self, m, it):
        ds = self.derives[it.key]
        groups = [it.fields] if it.k == "Struct" else [v.fields for v in it.variants]
        for d in ds & {"Debug", "Clone", "Copy", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash", "Default", "Serialize", "DeserializeOwned"}:
            for fs in groups:
                for f in fs:
                    skip = any(n == "skip" for n, k, v in self.attr_list(f.attrs, "serde"))
                    if d in ("Serialize", "DeserializeOwned") and skip: continue
                    if d == "DeserializeOwned" and isinstance(f.lowered, RefT): continue
                    if not self.implements(f.lowered, d): self.w.error(m, f.line, f"derive({d}): field {f.name}: {f.lowered!r} does not implement {d}")
        for a, b in (("Copy", "Clone"), ("Eq", "PartialEq"), ("Ord", "PartialOrd"), ("Ord", "Eq"), ("PartialOrd", "PartialEq")):
            if a in ds and b not in ds: self.w.error(m, it.line, f"derive {a} requires {b}")
        if it.k == "Enum" and "Default" in ds: self.w.error(m, it.line, "derive(Default) on enum")
        for mm, f in getattr(self, "pending_error_sources", []):
            if not self.implements(f.lowered, "Error"): self.w.error(mm, f.line, f"source field {f.name} is not an Error")
        for mm, line, f, trait in getattr(self, "pending_formats", []):
            if not self.implements(f.lowered, trait): self.w.error(mm, line, f"#[error] field {f.name}: {f.lowered!r} is not {trait}")
        self.pending_error_sources, self.pending_formats = [], []
        for a in it.attrs:
            if a.name == "serde":
                for n, k, v in a.value:
                    if n == "default" and not self.implements(Adt(it.key), "Default"): self.w.error(m, it.line, "serde(default) requires Default")

    def collect_impl(self, m, it):
        gens = [g.name for g in it.generics if g.k == "TypeParam"]
        sty = self.lower(it.ty, m, gens)
        if not isinstance(sty, Adt) or sty.name not in self.w.adts: self.w.error(m, it.line, f"impl for foreign type {sty!r}"); return
        key = sty.name
        it.selfty = sty
        for fn in it.fns:
            fn.key, fn.module = f"{key}::{fn.name}", m
            fn.sig = self.fn_sig(fn, m, gens, sty)
            self.fn_order.append((m, fn, it))
        if it.trait is None:
            for fn in it.fns:
                t = self.inherent.setdefault(key, {})
                if fn.name in t: self.w.error(m, fn.line, f"duplicate method {fn.name}")
                t[fn.name] = fn
            return
        names = [s.name for s in it.trait.segs]
        ent = self.w.lookup_path(m, names, it.line)
        if ent is None: self.w.error(m, it.line, f"unknown trait {names}"); return
        if ent[0] == "trait":
            tr = self.w.traits[ent[1]]
            want = {f.name for f in tr.fns if f.body is None}
            have = {f.name for f in it.fns}
            if want - have: self.w.error(m, it.line, f"missing trait items {want - have}")
            if have - {f.name for f in tr.fns}: self.w.error(m, it.line, "extra trait items")
            for fn in it.fns:
                proto = next(f for f in tr.fns if f.name == fn.name)
                ps = self.fn_sig(proto, tr.module, [], sty)
                same = ps.self_kind == fn.sig.self_kind and len(ps.params) == len(fn.sig.params) and all(self.u.would(a, b) for a, b in zip(ps.params, fn.sig.params)) and self.u.would(ps.ret, fn.sig.ret)
                if not same: self.w.error(m, fn.line, f"method {fn.name} does not match trait signature")
            self.trait_impls.setdefault(key, set()).add(ent[1])
        else:
            self.trait_impls.setdefault(key, set()).add(ent[1].split("::")[-1])
        for fn in it.fns: self.trait_methods.setdefault(key, {})[fn.name] = fn

    def fn_sig(self, fn, m, igens, sty):
        gens = [g.name for g in fn.generics if g.k == "TypeParam"]
        allg = list(igens) + gens
        if isinstance(sty, ParamT): allg.append("Self")
        bounds = []
        def add(ty, bs):
            for b in bs:
                if b.k in ("LifetimeBound", "MaybeBound"): continue
                seg = b.segs[-1]
                if seg.fn_sig is not None:
                    bounds.append((ty, "Fn", FnT([self.lower(x, m, allg, sty) for x in seg.fn_sig[0]], self.lower(seg.fn_sig[1], m, allg, sty) if seg.fn_sig[1] else UNIT)))
                    continue
                ent = self.w.lookup_path(m, [s.name for s in b.segs], b.line)
                if ent is None: self.w.error(m, b.line, f"unknown trait bound {seg.name}"); continue
                bounds.append((ty, ent[1] if ent[0] == "trait" else ent[1].split("::")[-1], None))
        for g in fn.generics:
            if g.k == "TypeParam": add(ParamT(g.name), g.bounds)
        for ty, bs in fn.where: add(self.lower(ty, m, allg, sty), bs)
        self.cur_bounds = bounds
        params = [self.lower(p.ty, m, allg, sty) for p in fn.params]
        ret = self.lower(fn.ret, m, allg, sty)
        need = self.lifetimes_needed(fn.ret)
        if need:
            if fn.self_kind not in ("ref", "mutref"):
                n = sum(self.lifetimes_needed(p.ty) for p in fn.params) + sum(self.hidden_lifetimes(p.ty, m) for p in fn.params)
                if n != 1: self.w.error(m, fn.line, f"missing lifetime specifier in return of {fn.name}")
        declared = {g.name for g in fn.generics if g.k == "LifetimeParam"}
        used = set()
        for p in fn.params: self.explicit_lifetimes(p.ty, used)
        self.explicit_lifetimes(fn.ret, used)
        extra = used - declared - {"'static", "'_"} - {g.name for g in getattr(fn, "impl_generics", [])}
        fn.lifetime_check = extra
        return Sig(fn.name, gens, bounds, fn.self_kind, sty, params, ret, fn, m, igens)
    def hidden_lifetimes(self, t, m):
        if t.k == "TPath":
            ent = self.w.lookup_path(m, [s.name for s in t.segs], t.line)
            if ent and ent[0] == "adt":
                d = self.w.adts[ent[1]]
                return sum(g.k == "LifetimeParam" for g in d.generics) - sum(a.k == "TLifetime" for a in t.segs[-1].args)
        if t.k in ("TRef", "TSlice"): return self.hidden_lifetimes(t.ty, m)
        return 0

    def implements(self, t, trait, bounds=None):
        t = res(t)
        if isinstance(t, Var):
            if t.kind == "int": return True
            return None
        if t is NEVER or isinstance(t, Prim) and t.name == "!": return True
        if isinstance(t, ParamT):
            for ty, b, _ in (bounds if bounds is not None else getattr(self, "active_bounds", [])):
                if res(ty).name == t.name and (b == trait or (b, trait) in (("Serialize", "Serialize"), ("DeserializeOwned", "DeserializeOwned"), ("Ord", "PartialOrd"), ("Ord", "Eq"), ("Ord", "PartialEq"), ("Copy", "Clone"))): return True
            return False
        if isinstance(t, Prim):
            if t.name == "str": return trait in {"Debug", "Display", "PartialEq", "Eq", "PartialOrd", "Ord", "Hash", "Serialize", "ToSql"}
            if trait in ("ToSql", "FromSql"): return t.name in {"i64", "i32", "u32", "u8", "bool", "f64"}
            if trait in ("Eq", "Ord", "Hash") and t.name in FLOATS: return False
            if trait in ("LowerHex",): return t.name in INTS
            return trait in ALLOBJ | {"Copy", "Display", "Serialize", "DeserializeOwned", "FromStr"}
        if isinstance(t, RefT):
            if trait == "Copy": return not t.mut
            if trait == "Clone": return not t.mut
            if trait in ("Default", "DeserializeOwned", "FromSql", "FromStr"): return False
            return self.implements(t.inner, trait, bounds)
        if isinstance(t, SliceT):
            if trait in ("Copy", "Clone", "Default", "Display"): return False
            return self.implements(t.inner, trait, bounds)
        if isinstance(t, ArrayT):
            if trait in ("Display", "Error"): return False
            return self.implements(t.inner, trait, bounds)
        if isinstance(t, TupleT):
            if trait in ("Display", "Error", "ToSql", "FromStr"): return False
            return all(self.implements(x, trait, bounds) for x in t.items)
        if isinstance(t, FnT): return trait in ("Clone", "Copy")
        if isinstance(t, DynT): return False
        if isinstance(t, Adt):
            if t.name in self.w.adts:
                if trait in self.derives.get(t.name, ()): return True
                return trait in self.trait_impls.get(t.name, ())
            if t.name in STRUCTURAL:
                if trait == "Default" and t.name in ALWAYS_DEFAULT: return True
                return trait in STRUCTURAL[t.name] and all(self.implements(a, trait, bounds) is not False for a in t.args)
            if t.name in STD_TRAITS: return trait in STD_TRAITS[t.name]
            return False
        raise RustError(f"implements {t!r} {trait}")

    def is_copy(self, t): return self.implements(t, "Copy") is True

    def iter_item(self, t):
        t = res(t)
        if isinstance(t, Adt):
            if t.name in ("Iter", "Vec", "BTreeSet", "Option"): return t.args[0]
            if t.name == "BTreeMap": return TupleT(t.args)
            if t.name == "Range": return t.args[0]
        if isinstance(t, ArrayT): return t.inner
        if isinstance(t, RefT):
            i = res(t.inner)
            if isinstance(i, Adt):
                if i.name in ("Vec", "BTreeSet", "Option"): return RefT(t.mut and i.name != "BTreeSet", i.args[0])
                if i.name == "BTreeMap": return TupleT([RefT(False, i.args[0]), RefT(t.mut, i.args[1])])
                if i.name == "Iter" and t.mut: return i.args[0]
            if isinstance(i, (SliceT, ArrayT)): return RefT(t.mut, i.inner)
        return None
    def deref_once(self, t):
        t = res(t)
        if isinstance(t, RefT): return t.inner
        if isinstance(t, Adt):
            if t.name == "Box": return t.args[0]
            if t.name == "Vec": return SliceT(t.args[0])
            if t.name in DEREF: return DEREF[t.name]
        return None
    def comparable(self, a, b):
        a, b = res(a), res(b)
        if isinstance(a, Var) or isinstance(b, Var): return self.u.unify(a, b)
        if isinstance(a, RefT) and isinstance(b, RefT): return self.comparable(a.inner, b.inner)
        S = lambda x: isinstance(x, Adt) and x.name == "String"
        s = lambda x: isinstance(x, Prim) and x.name == "str"
        rs = lambda x: isinstance(x, RefT) and s(res(x.inner))
        if (S(a) and (s(b) or rs(b))) or (S(b) and (s(a) or rs(a))): return True
        if isinstance(a, Adt) and a.name == "OsStr" and s(b): return True
        if isinstance(a, Adt) and a.name == "JsonValue" and (S(b) or s(b) or rs(b) or (isinstance(b, Prim) and b.name in INTS | {"bool"})): return True
        def seq(x):
            if isinstance(x, Adt) and x.name == "Vec": return x.args[0]
            if isinstance(x, (ArrayT, SliceT)): return x.inner
            return None
        if seq(a) is not None:
            bb = res(b.inner) if isinstance(b, RefT) else b
            if seq(bb) is not None and not (isinstance(b, RefT) and isinstance(a, SliceT)): return self.comparable(seq(a), seq(bb))
        if isinstance(a, RefT) and isinstance(b, Adt) and b.name == "Vec" and seq(res(a.inner)) is not None: return self.comparable(seq(res(a.inner)), seq(b))
        if self.u.attempt(a, b): return self.implements(a, "PartialEq") is not False
        return False

def parse_format(fmt):
    out, i = [], 0
    while i < len(fmt):
        c = fmt[i]
        if c == "{":
            if fmt[i + 1:i + 2] == "{": i += 2; continue
            j = fmt.index("}", i)
            body = fmt[i + 1:j]
            name, _, spec = body.partition(":")
            out.append((name, spec)); i = j + 1
        elif c == "}":
            if fmt[i + 1:i + 2] != "}": raise RustError(f"unmatched }} in format {fmt!r}")
            i += 2
        else: i += 1
    return out
