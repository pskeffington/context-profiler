from rparser import RustError

class Ty:
    __slots__ = ()

class Prim(Ty):
    __slots__ = ("name",)
    def __init__(self, name): self.name = name
    def __repr__(self): return self.name

class Adt(Ty):
    __slots__ = ("name", "args")
    def __init__(self, name, args=()): self.name, self.args = name, tuple(args)
    def __repr__(self):
        n = self.name.split("::")[-1]
        return n + (f"<{', '.join(map(repr, self.args))}>" if self.args else "")

class RefT(Ty):
    __slots__ = ("mut", "inner")
    def __init__(self, mut, inner): self.mut, self.inner = mut, inner
    def __repr__(self): return ("&mut " if self.mut else "&") + repr(self.inner)

class SliceT(Ty):
    __slots__ = ("inner",)
    def __init__(self, inner): self.inner = inner
    def __repr__(self): return f"[{self.inner!r}]"

class ArrayT(Ty):
    __slots__ = ("inner", "n")
    def __init__(self, inner, n): self.inner, self.n = inner, n
    def __repr__(self): return f"[{self.inner!r}; {self.n}]"

class TupleT(Ty):
    __slots__ = ("items",)
    def __init__(self, items): self.items = tuple(items)
    def __repr__(self): return "(" + ", ".join(map(repr, self.items)) + ("," if len(self.items) == 1 else "") + ")"

class FnT(Ty):
    __slots__ = ("params", "ret", "closure")
    def __init__(self, params, ret, closure=None): self.params, self.ret, self.closure = tuple(params), ret, closure
    def __repr__(self): return "fn(" + ", ".join(map(repr, self.params)) + f") -> {self.ret!r}"

class ParamT(Ty):
    __slots__ = ("name",)
    def __init__(self, name): self.name = name
    def __repr__(self): return self.name

class DynT(Ty):
    __slots__ = ("trait",)
    def __init__(self, trait): self.trait = trait
    def __repr__(self): return "dyn " + self.trait.split("::")[-1]

class ProjT(Ty):
    __slots__ = ("kind", "arg")
    def __init__(self, kind, arg): self.kind, self.arg = kind, arg
    def __repr__(self): return f"{self.kind}<{self.arg!r}>"

class Var(Ty):
    __slots__ = ("id", "kind", "link", "line")
    count = 0
    def __init__(self, kind="ty", line=0):
        Var.count += 1
        self.id, self.kind, self.link, self.line = Var.count, kind, None, line
    def __repr__(self):
        return repr(self.link) if self.link is not None else ("{integer}" if self.kind == "int" else "{float}" if self.kind == "float" else f"?{self.id}")

NEVER = Prim("!")
UNIT = TupleT(())
BOOL, CHAR, STR = Prim("bool"), Prim("char"), Prim("str")
INTS = {"u8", "u16", "u32", "u64", "u128", "usize", "i8", "i16", "i32", "i64", "i128", "isize"}
FLOATS = {"f32", "f64"}
PRIMS = {n: Prim(n) for n in INTS | FLOATS | {"bool", "char", "str"}}
PRIMS["!"] = NEVER
U8, U64, USIZE, I64, I32 = (PRIMS[n] for n in ("u8", "u64", "usize", "i64", "i32"))
STRING = Adt("String")
STRREF = RefT(False, PRIMS["str"])

def res(t):
    while isinstance(t, Var) and t.link is not None:
        t = t.link
    return t

class Trail:
    def __init__(self): self.log = []
    def mark(self): return len(self.log)
    def rollback(self, m):
        while len(self.log) > m:
            v, kind = self.log.pop()
            v.link, v.kind = None, kind
    def bind(self, v, t):
        self.log.append((v, v.kind))
        v.link = t

def deep(t):
    t = res(t)
    if isinstance(t, Adt): return Adt(t.name, [deep(a) for a in t.args]) if t.args else t
    if isinstance(t, RefT): return RefT(t.mut, deep(t.inner))
    if isinstance(t, SliceT): return SliceT(deep(t.inner))
    if isinstance(t, ArrayT): return ArrayT(deep(t.inner), t.n)
    if isinstance(t, TupleT): return TupleT([deep(a) for a in t.items])
    if isinstance(t, FnT): return FnT([deep(a) for a in t.params], deep(t.ret), t.closure)
    if isinstance(t, ProjT): return ProjT(t.kind, deep(t.arg))
    return t

def has_var(t):
    t = res(t)
    if isinstance(t, Var): return t.kind == "ty"
    if isinstance(t, Adt): return any(has_var(a) for a in t.args)
    if isinstance(t, (RefT, SliceT, ArrayT)): return has_var(t.inner)
    if isinstance(t, TupleT): return any(has_var(a) for a in t.items)
    if isinstance(t, FnT): return any(has_var(a) for a in t.params) or has_var(t.ret)
    if isinstance(t, ProjT): return has_var(t.arg)
    return False

def subst(t, m):
    t = res(t)
    if isinstance(t, ParamT): return m.get(t.name, t)
    if isinstance(t, Adt): return Adt(t.name, [subst(a, m) for a in t.args]) if t.args else t
    if isinstance(t, RefT): return RefT(t.mut, subst(t.inner, m))
    if isinstance(t, SliceT): return SliceT(subst(t.inner, m))
    if isinstance(t, ArrayT): return ArrayT(subst(t.inner, m), t.n)
    if isinstance(t, TupleT): return TupleT([subst(a, m) for a in t.items])
    if isinstance(t, FnT): return FnT([subst(a, m) for a in t.params], subst(t.ret, m), t.closure)
    if isinstance(t, ProjT): return ProjT(t.kind, subst(t.arg, m))
    return t

class Unifier:
    def __init__(self): self.trail = Trail()
    def occurs(self, v, t):
        t = res(t)
        if t is v: return True
        if isinstance(t, Adt): return any(self.occurs(v, a) for a in t.args)
        if isinstance(t, (RefT, SliceT, ArrayT)): return self.occurs(v, t.inner)
        if isinstance(t, TupleT): return any(self.occurs(v, a) for a in t.items)
        if isinstance(t, FnT): return any(self.occurs(v, a) for a in t.params) or self.occurs(v, t.ret)
        return False
    def unify(self, a, b):
        a, b = res(a), res(b)
        if a is b: return True
        if isinstance(a, Var) or isinstance(b, Var):
            if not isinstance(a, Var) or (isinstance(b, Var) and b.kind == "ty" and a.kind != "ty"):
                a, b = b, a
            if isinstance(b, Var):
                if a.kind != "ty" and b.kind != "ty" and a.kind != b.kind: return False
                self.trail.bind(a, b); return True
            if a.kind == "int" and not (isinstance(b, Prim) and b.name in INTS): return False
            if a.kind == "float" and not (isinstance(b, Prim) and b.name in FLOATS): return False
            if self.occurs(a, b): return False
            self.trail.bind(a, b); return True
        if type(a) is not type(b): return False
        if isinstance(a, Prim): return a.name == b.name
        if isinstance(a, Adt): return a.name == b.name and len(a.args) == len(b.args) and all(self.unify(x, y) for x, y in zip(a.args, b.args))
        if isinstance(a, RefT): return a.mut == b.mut and self.unify(a.inner, b.inner)
        if isinstance(a, SliceT): return self.unify(a.inner, b.inner)
        if isinstance(a, ArrayT): return (a.n is None or b.n is None or a.n == b.n) and self.unify(a.inner, b.inner)
        if isinstance(a, TupleT): return len(a.items) == len(b.items) and all(self.unify(x, y) for x, y in zip(a.items, b.items))
        if isinstance(a, FnT): return len(a.params) == len(b.params) and all(self.unify(x, y) for x, y in zip(a.params, b.params)) and self.unify(a.ret, b.ret)
        if isinstance(a, ParamT): return a.name == b.name
        if isinstance(a, DynT): return a.trait == b.trait
        return False
    def attempt(self, a, b):
        m = self.trail.mark()
        if self.unify(a, b): return True
        self.trail.rollback(m)
        return False
    def would(self, a, b):
        m = self.trail.mark()
        ok = self.unify(a, b)
        self.trail.rollback(m)
        return ok
