import re

class RustError(Exception):
    pass

class Tok:
    __slots__ = ("kind", "text", "value", "line", "col", "suffix")
    def __init__(self, kind, text, value, line, col, suffix=None):
        self.kind, self.text, self.value, self.line, self.col, self.suffix = kind, text, value, line, col, suffix
    def __repr__(self):
        return f"{self.kind}:{self.text!r}@{self.line}"

PUNCT = ["<<=", ">>=", "...", "..=", "::", "->", "=>", "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "/=", "%=", "^=", "&=", "|=", "<<", ">>", "..",
         "{", "}", "(", ")", "[", "]", "<", ">", ",", ";", ":", ".", "=", "+", "-", "*", "/", "%", "^", "!", "&", "|", "@", "#", "$", "?", "~"]
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUM = re.compile(r"0x[0-9a-fA-F_]+|0b[01_]+|[0-9][0-9_]*(\.[0-9][0-9_]*)?([eE][+-]?[0-9]+)?")
SUFFIX = re.compile(r"(u8|u16|u32|u64|u128|usize|i8|i16|i32|i64|i128|isize|f32|f64)\b")

def unescape(body, line):
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out.append(c); i += 1; continue
        n = body[i + 1]
        simple = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "0": "\0", "'": "'", '"': '"'}
        if n in simple:
            out.append(simple[n]); i += 2
        elif n == "x":
            out.append(chr(int(body[i + 2:i + 4], 16))); i += 4
        elif n == "u":
            end = body.index("}", i)
            out.append(chr(int(body[i + 3:end].replace("_", ""), 16))); i = end + 1
        elif n == "\n":
            i += 2
            while i < len(body) and body[i] in " \t\n\r":
                i += 1
        else:
            raise RustError(f"line {line}: bad escape \\{n}")
    return "".join(out)

def lex(src, name="<src>"):
    toks, i, line, start = [], 0, 1, 0
    n = len(src)
    def add(kind, text, value=None, suffix=None):
        toks.append(Tok(kind, text, value, line, i - start + 1, suffix))
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1; i += 1; start = i; continue
        if c in " \t\r":
            i += 1; continue
        if src.startswith("//", i) or src.startswith("/*", i):
            raise RustError(f"{name}:{line}: comment present")
        m = re.match(r"(b?)r(#*)\"", src[i:])
        if m:
            close = '"' + m.group(2)
            b = i + m.end(); e = src.index(close, b)
            text = src[b:e]
            add("bytestr" if m.group(1) else "str", src[i:e + len(close)], text)
            line += text.count("\n"); i = e + len(close); continue
        if c == '"' or src.startswith('b"', i):
            b = i + (1 if c == '"' else 2); e = b
            while src[e] != '"':
                e += 2 if src[e] == "\\" else 1
            body = src[b:e]
            add("str" if c == '"' else "bytestr", src[i:e + 1], unescape(body, line))
            line += body.count("\n"); i = e + 1; continue
        if c == "'" or src.startswith("b'", i):
            off = 1 if c == "'" else 2
            m = re.match(r"(\\u\{[0-9a-fA-F_]+\}|\\x[0-9a-fA-F]{2}|\\.|[^\\'])'", src[i + off:], re.S)
            if m:
                add("char" if off == 1 else "byte", src[i:i + off + m.end()], unescape(m.group(1), line))
                i += off + m.end(); continue
            m = re.match(r"'([A-Za-z_][A-Za-z0-9_]*)", src[i:])
            if not m:
                raise RustError(f"{name}:{line}: bad quote")
            add("lifetime", m.group(0), m.group(1)); i += m.end(); continue
        m = IDENT.match(src, i)
        if m:
            add("ident", m.group(0), m.group(0)); i = m.end(); continue
        if c.isdigit():
            m = NUM.match(src, i)
            text = m.group(0)
            if m.group(1) and src[m.end():m.end() + 1] == ".":
                pass
            j = m.end()
            s = SUFFIX.match(src, j) or (SUFFIX.match(src, j + 1) if src[j:j + 1] == "_" else None)
            is_float = m.group(1) is not None or (m.group(2) is not None and not text.startswith("0x"))
            suffix = s.group(1) if s else None
            clean = text.replace("_", "")
            value = float(clean) if is_float else int(clean, 0) if clean[:2] in ("0x", "0b") else int(clean)
            add("float" if is_float else "int", text, value, suffix)
            i = s.end() if s else j
            continue
        for p in PUNCT:
            if src.startswith(p, i):
                add("punct", p); i += len(p); break
        else:
            raise RustError(f"{name}:{line}: unexpected {c!r}")
    toks.append(Tok("eof", "", None, line, 0))
    return toks

class N:
    def __init__(self, k, line, **kw):
        self.k, self.line = k, line
        self.__dict__.update(kw)
    def __repr__(self):
        return f"{self.k}({', '.join(f'{a}={b!r}' for a, b in self.__dict__.items() if a not in ('k', 'line'))})"

KEYWORDS = {"as", "break", "const", "continue", "crate", "else", "enum", "extern", "false", "fn", "for", "if", "impl", "in", "let", "loop", "match", "mod", "move", "mut", "pub", "ref", "return", "self", "Self", "static", "struct", "super", "trait", "true", "type", "unsafe", "use", "where", "while", "async", "await", "dyn"}
BINOPS = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 3, ">": 3, "<=": 3, ">=": 3, "|": 4, "^": 5, "&": 6, "<<": 7, ">>": 7, "+": 8, "-": 8, "*": 9, "/": 9, "%": 9}
ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "^=", "&=", "|=", "<<=", ">>="}

class Parser:
    def __init__(self, src, name):
        self.name = name
        self.t = lex(src, name)
        self.i = 0

    def err(self, msg):
        t = self.t[self.i]
        raise RustError(f"{self.name}:{t.line}:{t.col}: {msg}, found {t.text!r}")
    @property
    def tok(self):
        return self.t[self.i]
    def peek(self, k=1):
        return self.t[min(self.i + k, len(self.t) - 1)]
    def at(self, text):
        t = self.tok
        return t.text == text and t.kind in ("punct", "ident")
    def eat(self, text):
        if self.at(text):
            self.i += 1
            return True
        return False
    def expect(self, text):
        if text == ">" and self.tok.kind == "punct" and self.tok.text in (">>", ">=", ">>="):
            t = self.tok
            self.t[self.i] = Tok("punct", t.text[1:], None, t.line, t.col + 1)
            return t
        if not self.at(text):
            self.err(f"expected {text!r}")
        self.i += 1
        return self.t[self.i - 1]
    def ident(self):
        t = self.tok
        if t.kind != "ident" or t.text in KEYWORDS:
            self.err("expected identifier")
        self.i += 1
        return t.text

    def attributes(self):
        attrs = []
        while self.at("#"):
            line = self.tok.line
            self.i += 1
            inner = self.eat("!")
            self.expect("[")
            depth, start = 1, self.i
            while depth:
                t = self.tok
                if t.kind == "eof":
                    self.err("unterminated attribute")
                if t.kind == "punct" and t.text in "([{":
                    depth += 1
                elif t.kind == "punct" and t.text in ")]}":
                    depth -= 1
                self.i += 1
            attrs.append(parse_attr(self.t[start:self.i - 1], line, inner))
        return attrs

    def file(self):
        items = []
        attrs = self.attributes()
        inner = [a for a in attrs if a.inner]
        attrs = [a for a in attrs if not a.inner]
        while self.tok.kind != "eof":
            items.append(self.item(attrs))
            attrs = self.attributes()
        return N("File", 1, items=items, attrs=inner)

    def visibility(self):
        if self.eat("pub"):
            if self.at("(") and self.peek().text in ("crate", "super", "in", "self"):
                self.i += 1
                while not self.eat(")"):
                    self.i += 1
                return "crate"
            return "pub"
        return None

    def item(self, attrs):
        line = self.tok.line
        vis = self.visibility()
        t = self.tok.text
        if t == "use":
            self.i += 1
            tree = self.use_tree()
            self.expect(";")
            return N("Use", line, tree=tree, vis=vis, attrs=attrs)
        if t == "mod":
            self.i += 1
            name = self.ident()
            if self.eat(";"):
                return N("Mod", line, name=name, items=None, vis=vis, attrs=attrs)
            self.expect("{")
            items = []
            while not self.eat("}"):
                items.append(self.item(self.attributes()))
            return N("Mod", line, name=name, items=items, vis=vis, attrs=attrs)
        if t in ("const", "static") and self.peek().text != "fn":
            self.i += 1
            name = self.ident()
            self.expect(":")
            ty = self.type()
            self.expect("=")
            value = self.expr()
            self.expect(";")
            return N("Const", line, name=name, ty=ty, value=value, vis=vis, attrs=attrs)
        if t == "type":
            self.i += 1
            name = self.ident()
            generics = self.generics()
            self.expect("=")
            ty = self.type()
            self.expect(";")
            return N("Alias", line, name=name, generics=generics, ty=ty, vis=vis, attrs=attrs)
        if t == "struct":
            return self.struct(line, vis, attrs)
        if t == "enum":
            return self.enum(line, vis, attrs)
        if t == "impl":
            return self.impl(line, attrs)
        if t == "trait":
            self.i += 1
            name = self.ident()
            generics = self.generics()
            supers = self.bounds() if self.eat(":") else []
            self.expect("{")
            fns = []
            while not self.eat("}"):
                a = self.attributes()
                fns.append(self.function(a, self.visibility()))
            return N("Trait", line, name=name, generics=generics, supers=supers, fns=fns, vis=vis, attrs=attrs)
        if t in ("fn", "const"):
            return self.function(attrs, vis)
        self.err("expected item")

    def use_tree(self):
        path = []
        while True:
            if self.eat("*"):
                return N("UseGlob", self.tok.line, path=path)
            if self.eat("{"):
                subs = []
                while not self.eat("}"):
                    subs.append(self.use_tree())
                    if not self.at("}"):
                        self.expect(",")
                return N("UseGroup", self.tok.line, path=path, subs=subs)
            t = self.tok
            if t.kind != "ident":
                self.err("expected path segment")
            self.i += 1
            path.append(t.text)
            if self.eat("::"):
                continue
            alias = None
            if self.eat("as"):
                alias = self.tok.text
                self.i += 1
            return N("UsePath", t.line, path=path, alias=alias)

    def generics(self):
        params = []
        if self.eat("<"):
            while not self.at(">"):
                if self.tok.kind == "lifetime":
                    lt = self.tok.text
                    self.i += 1
                    if self.eat(":"):
                        self.bounds()
                    params.append(N("LifetimeParam", self.tok.line, name=lt))
                else:
                    name = self.ident()
                    bounds = self.bounds() if self.eat(":") else []
                    params.append(N("TypeParam", self.tok.line, name=name, bounds=bounds))
                if not self.eat(","):
                    break
            self.expect(">")
        return params

    def bounds(self):
        out = []
        while True:
            if self.tok.kind == "lifetime":
                out.append(N("LifetimeBound", self.tok.line, name=self.tok.text)); self.i += 1
            elif self.eat("?"):
                out.append(N("MaybeBound", self.tok.line, ty=self.type()))
            elif self.eat("("):
                out.append(self.path_type()); self.expect(")")
            else:
                out.append(self.path_type())
            if not self.eat("+"):
                return out

    def where(self):
        clauses = []
        if self.eat("where"):
            while not (self.at("{") or self.at(";")):
                if self.tok.kind == "lifetime":
                    self.i += 1; self.expect(":"); self.bounds()
                else:
                    ty = self.type()
                    self.expect(":")
                    clauses.append((ty, self.bounds()))
                if not self.eat(","):
                    break
        return clauses

    def struct(self, line, vis, attrs):
        self.expect("struct")
        name = self.ident()
        generics = self.generics()
        where = self.where()
        if self.eat(";"):
            return N("Struct", line, name=name, generics=generics, fields=[], style="unit", vis=vis, attrs=attrs)
        if self.eat("("):
            fields = self.tuple_fields()
            self.expect(";")
            return N("Struct", line, name=name, generics=generics, fields=fields, style="tuple", vis=vis, attrs=attrs)
        return N("Struct", line, name=name, generics=generics, fields=self.named_fields(), style="named", vis=vis, attrs=attrs)

    def named_fields(self):
        self.expect("{")
        fields = []
        while not self.eat("}"):
            a = self.attributes()
            line = self.tok.line
            v = self.visibility()
            name = self.ident()
            self.expect(":")
            fields.append(N("Field", line, name=name, ty=self.type(), vis=v, attrs=a))
            if not self.at("}"):
                self.expect(",")
        return fields

    def tuple_fields(self):
        fields = []
        while not self.eat(")"):
            a = self.attributes()
            v = self.visibility()
            fields.append(N("Field", self.tok.line, name=str(len(fields)), ty=self.type(), vis=v, attrs=a))
            if not self.at(")"):
                self.expect(",")
        return fields

    def enum(self, line, vis, attrs):
        self.expect("enum")
        name = self.ident()
        generics = self.generics()
        self.expect("{")
        variants = []
        while not self.eat("}"):
            a = self.attributes()
            vline = self.tok.line
            vname = self.ident()
            if self.at("{"):
                variants.append(N("Variant", vline, name=vname, style="named", fields=self.named_fields(), attrs=a))
            elif self.eat("("):
                variants.append(N("Variant", vline, name=vname, style="tuple", fields=self.tuple_fields(), attrs=a))
            else:
                variants.append(N("Variant", vline, name=vname, style="unit", fields=[], attrs=a))
            if not self.at("}"):
                self.expect(",")
        return N("Enum", line, name=name, generics=generics, variants=variants, vis=vis, attrs=attrs)

    def impl(self, line, attrs):
        self.expect("impl")
        generics = self.generics()
        ty = self.type()
        trait = None
        if self.eat("for"):
            trait = ty
            ty = self.type()
        where = self.where()
        self.expect("{")
        fns = []
        while not self.eat("}"):
            a = self.attributes()
            fns.append(self.function(a, self.visibility()))
        return N("Impl", line, generics=generics, trait=trait, ty=ty, where=where, fns=fns, attrs=attrs)

    def function(self, attrs, vis):
        line = self.tok.line
        self.eat("const")
        self.expect("fn")
        name = self.ident()
        generics = self.generics()
        self.expect("(")
        self_kind, params = None, []
        first = True
        while not self.eat(")"):
            a = self.attributes()
            if first:
                save = self.i
                kind = "value"
                if self.eat("&"):
                    kind = "ref"
                    if self.tok.kind == "lifetime":
                        self.i += 1
                    if self.eat("mut"):
                        kind = "mutref"
                elif self.at("mut") and self.peek().text == "self":
                    self.i += 1
                    kind = "mutvalue"
                if self.eat("self"):
                    self_kind = kind
                    first = False
                    if not self.at(")"):
                        self.expect(",")
                    continue
                self.i = save
            first = False
            pat = self.pattern()
            self.expect(":")
            params.append(N("Param", pat.line, pat=pat, ty=self.type()))
            if not self.at(")"):
                self.expect(",")
        ret = self.type() if self.eat("->") else None
        where = self.where()
        body = None if self.eat(";") else self.block()
        return N("Fn", line, name=name, generics=generics, self_kind=self_kind, params=params, ret=ret, where=where, body=body, vis=vis, attrs=attrs)

    def type(self):
        line = self.tok.line
        if self.eat("("):
            items = []
            while not self.eat(")"):
                items.append(self.type())
                if self.at(")"):
                    if len(items) == 1:
                        self.i += 1
                        return items[0]
                    continue
                self.expect(",")
            return N("TTuple", line, items=items)
        if self.at("&&"):
            t = self.tok
            self.t[self.i] = Tok("punct", "&", None, t.line, t.col + 1)
            return N("TRef", line, mut=False, lifetime=None, ty=self.type())
        if self.eat("&"):
            lt = None
            if self.tok.kind == "lifetime":
                lt = self.tok.text
                self.i += 1
            m = self.eat("mut")
            return N("TRef", line, mut=m, lifetime=lt, ty=self.type_no_plus())
        if self.eat("["):
            inner = self.type()
            if self.eat(";"):
                size = self.expr()
                self.expect("]")
                return N("TArray", line, ty=inner, size=size)
            self.expect("]")
            return N("TSlice", line, ty=inner)
        if self.eat("!"):
            return N("TNever", line)
        if self.eat("_"):
            return N("TInfer", line)
        if self.eat("dyn"):
            return N("TDyn", line, bounds=self.bounds())
        if self.eat("impl"):
            return N("TImpl", line, bounds=self.bounds())
        return self.path_type()

    def type_no_plus(self):
        if self.at("dyn"):
            line = self.tok.line
            self.i += 1
            return N("TDyn", line, bounds=[self.path_type()])
        return self.type()

    def path_type(self):
        line = self.tok.line
        segs = []
        self.eat("::")
        while True:
            t = self.tok
            if t.kind != "ident" or (t.text in KEYWORDS and t.text not in ("self", "Self", "super", "crate")):
                self.err("expected type")
            self.i += 1
            args, fn_sig = [], None
            if self.at("<") :
                args = self.generic_args()
            elif t.text in ("Fn", "FnMut", "FnOnce") and self.eat("("):
                ps = []
                while not self.eat(")"):
                    ps.append(self.type())
                    if not self.at(")"):
                        self.expect(",")
                fn_sig = (ps, self.type() if self.eat("->") else None)
            segs.append(N("Seg", t.line, name=t.text, args=args, fn_sig=fn_sig))
            if not (self.at("::") and self.peek().kind == "ident"):
                break
            self.i += 1
        return N("TPath", line, segs=segs)

    def generic_args(self):
        self.expect("<")
        args = []
        while not (self.tok.kind == "punct" and self.tok.text.startswith(">")):
            if self.tok.kind == "lifetime":
                args.append(N("TLifetime", self.tok.line, name=self.tok.text))
                self.i += 1
            elif self.tok.kind == "ident" and self.peek().text == "=" and self.peek().kind == "punct":
                name = self.ident()
                self.expect("=")
                args.append(N("TAssoc", self.tok.line, name=name, ty=self.type()))
            else:
                args.append(self.type())
            if not self.eat(","):
                break
        self.expect(">")
        return args

    def pattern(self):
        line = self.tok.line
        self.eat("|")
        first = self.pattern_single()
        if not self.at("|"):
            return first
        alts = [first]
        while self.eat("|"):
            alts.append(self.pattern_single())
        return N("POr", line, alts=alts)

    def pattern_single(self):
        t = self.tok
        line = t.line
        if self.eat("_"):
            return N("PWild", line)
        if self.eat(".."):
            return N("PRest", line)
        if self.at("&&"):
            self.i += 1
            m = self.eat("mut")
            return N("PRef", line, mut=False, pat=N("PRef", line, mut=m, pat=self.pattern_single()))
        if self.eat("&"):
            m = self.eat("mut")
            return N("PRef", line, mut=m, pat=self.pattern_single())
        if self.eat("("):
            items = []
            while not self.eat(")"):
                items.append(self.pattern())
                if self.at(")") and len(items) == 1 and self.t[self.i - 1].text != ",":
                    self.i += 1
                    return items[0]
                if not self.at(")"):
                    self.expect(",")
            return N("PTuple", line, items=items)
        if self.eat("["):
            items = []
            while not self.eat("]"):
                items.append(self.pattern())
                if not self.at("]"):
                    self.expect(",")
            return N("PSlice", line, items=items)
        if t.kind in ("int", "float", "str", "char", "byte") or self.at("-") or self.at("true") or self.at("false"):
            neg = self.eat("-")
            lit = self.primary()
            if neg:
                lit.value = -lit.value
            if self.eat("..="):
                hi = self.primary()
                return N("PRange", line, lo=lit, hi=hi)
            return N("PLit", line, lit=lit)
        if self.at("ref") or self.at("mut") or (t.kind == "ident" and t.text not in KEYWORDS and self.peek().text not in ("::", "(", "{") and (t.text[0].islower() or t.text[0] == "_")):
            by_ref = self.eat("ref")
            m = self.eat("mut")
            name = self.ident()
            sub = self.pattern_single() if self.eat("@") else None
            return N("PBind", line, name=name, by_ref=by_ref, mut=m, sub=sub)
        path = self.expr_path()
        if self.eat("("):
            items = []
            while not self.eat(")"):
                items.append(self.pattern())
                if not self.at(")"):
                    self.expect(",")
            return N("PTupleStruct", line, path=path, items=items)
        if self.eat("{"):
            fields, rest = [], False
            while not self.eat("}"):
                if self.eat(".."):
                    rest = True
                    self.expect("}")
                    break
                fl = self.tok.line
                if self.at("ref") or self.at("mut"):
                    p = self.pattern_single()
                    fields.append((p.name, p))
                else:
                    name = self.ident()
                    if self.eat(":"):
                        fields.append((name, self.pattern()))
                    else:
                        fields.append((name, N("PBind", fl, name=name, by_ref=False, mut=False, sub=None)))
                if not self.at("}"):
                    self.expect(",")
            return N("PStruct", line, path=path, fields=fields, rest=rest)
        return N("PPath", line, path=path)

    def block(self):
        line = self.tok.line
        self.expect("{")
        stmts, tail = [], None
        while not self.eat("}"):
            if self.eat(";"):
                continue
            sl = self.tok.line
            attrs = self.attributes()
            t = self.tok.text
            if self.tok.kind == "ident" and (t in ("use", "fn", "struct", "enum", "impl", "trait", "mod", "type") or (t == "const" and self.peek().kind == "ident")):
                stmts.append(N("SItem", sl, item=self.item(attrs)))
                continue
            if self.at("let"):
                self.i += 1
                pat = self.pattern()
                ty = self.type() if self.eat(":") else None
                init = self.expr() if self.eat("=") else None
                els = self.block() if self.eat("else") else None
                self.expect(";")
                stmts.append(N("SLet", sl, pat=pat, ty=ty, init=init, els=els))
                continue
            e = self.expr(stmt=True)
            if self.eat(";"):
                stmts.append(N("SExpr", sl, e=e, semi=True))
            elif self.at("}"):
                tail = e
            elif e.k in ("If", "Match", "Block", "While", "For", "Loop", "IfLet"):
                stmts.append(N("SExpr", sl, e=e, semi=False))
            else:
                self.err("expected ';' or '}'")
        return N("Block", line, stmts=stmts, tail=tail, end=self.t[self.i - 1].line)

    def expr(self, no_struct=False, stmt=False):
        old = getattr(self, "ns", False)
        self.ns = no_struct
        try:
            return self.assign(stmt)
        finally:
            self.ns = old

    def assign(self, stmt=False):
        line = self.tok.line
        left = self.range(stmt)
        if self.tok.kind == "punct" and self.tok.text in ASSIGN:
            op = self.tok.text
            self.i += 1
            right = self.assign()
            return N("Assign", line, op=op, left=left, right=right)
        return left

    def range(self, stmt=False):
        line = self.tok.line
        if self.at("..") or self.at("..="):
            incl = self.tok.text == "..="
            self.i += 1
            hi = self.binary(1) if self.starts_expr() else None
            return N("Range", line, lo=None, hi=hi, incl=incl)
        left = self.binary(1, stmt)
        if self.at("..") or self.at("..="):
            incl = self.tok.text == "..="
            self.i += 1
            hi = self.binary(1) if self.starts_expr() else None
            return N("Range", line, lo=left, hi=hi, incl=incl)
        return left

    def starts_expr(self):
        t = self.tok
        if t.kind == "eof":
            return False
        if t.kind == "punct":
            if t.text == "{":
                return not self.ns
            return t.text in ("(", "[", "-", "!", "*", "&", "&&", "|", "||", "::")
        if t.kind == "ident":
            return t.text not in ("as", "else", "in", "where")
        return True

    def binary(self, prec, stmt=False):
        line = self.tok.line
        left = self.unary(stmt)
        if stmt and left.k in ("If", "Match", "Block", "While", "For", "Loop") and not self.at(".") and not self.at("?"):
            return left
        while True:
            if self.at("as"):
                self.i += 1
                left = N("Cast", line, e=left, ty=self.type_no_plus())
                continue
            t = self.tok
            if t.kind != "punct" or t.text not in BINOPS or BINOPS[t.text] < prec:
                return left
            p = BINOPS[t.text]
            self.i += 1
            right = self.binary(p + 1)
            if p == 3 and left.k == "Binary" and BINOPS.get(left.op) == 3 and not getattr(left, "paren", False):
                self.err("chained comparison")
            left = N("Binary", t.line, op=t.text, left=left, right=right)

    def unary(self, stmt=False):
        line = self.tok.line
        if self.at("&&"):
            self.i += 1
            m = self.eat("mut")
            return N("Ref", line, mut=False, e=N("Ref", line, mut=m, e=self.unary()))
        if self.eat("&"):
            m = self.eat("mut")
            return N("Ref", line, mut=m, e=self.unary())
        if self.eat("*"):
            return N("Deref", line, e=self.unary())
        if self.eat("-"):
            return N("Unary", line, op="-", e=self.unary())
        if self.eat("!"):
            return N("Unary", line, op="!", e=self.unary())
        return self.postfix(self.primary(stmt), stmt)

    def postfix(self, e, stmt=False):
        if stmt and e.k in ("If", "Match", "Block", "While", "For", "Loop") and not self.at("."):
            return e
        while True:
            line = self.tok.line
            if self.eat("?"):
                e = N("Try", line, e=e)
            elif self.eat("("):
                e = N("Call", line, f=e, args=self.args(")"))
            elif self.eat("["):
                old, self.ns = self.ns, False
                idx = self.range()
                self.ns = old
                self.expect("]")
                e = N("Index", line, e=e, idx=idx)
            elif self.at(".") :
                self.i += 1
                if self.tok.kind == "int":
                    e = N("Field", line, e=e, name=self.tok.text)
                    self.i += 1
                    continue
                if self.tok.kind == "float":
                    a, b = self.tok.text.split(".")
                    self.i += 1
                    e = N("Field", line, e=N("Field", line, e=e, name=a), name=b)
                    continue
                name = self.ident()
                targs = None
                if self.at("::"):
                    self.i += 1
                    targs = self.generic_args()
                if self.eat("("):
                    e = N("MethodCall", line, recv=e, name=name, targs=targs, args=self.args(")"))
                else:
                    e = N("Field", line, e=e, name=name)
            else:
                return e

    def args(self, close):
        old, self.ns = self.ns, False
        out = []
        while not self.eat(close):
            out.append(self.assign())
            if not self.at(close):
                self.expect(",")
        self.ns = old
        return out

    def expr_path(self):
        line = self.tok.line
        segs = []
        self.eat("::")
        while True:
            if self.at("<") and not segs:
                self.err("qualified paths unsupported")
            t = self.tok
            if t.kind != "ident" or (t.text in KEYWORDS and t.text not in ("self", "Self", "super", "crate")):
                self.err("expected path")
            self.i += 1
            args = None
            if self.at("::") and self.peek().text == "<":
                self.i += 1
                args = self.generic_args()
            segs.append(N("Seg", t.line, name=t.text, args=args))
            if not self.eat("::"):
                break
        return N("Path", line, segs=segs)

    def cond(self):
        line = self.tok.line
        if self.at("let"):
            self.i += 1
            pat = self.pattern()
            self.expect("=")
            old, self.ns = self.ns, True
            e = self.binary(3)
            self.ns = old
            c = N("LetCond", line, pat=pat, e=e)
            if self.at("&&"):
                self.err("let chains need edition 2024")
            return c
        return self.expr(no_struct=True)

    def primary(self, stmt=False):
        t = self.tok
        line = t.line
        if t.kind in ("int", "float", "str", "bytestr", "char", "byte"):
            self.i += 1
            return N("Lit", line, kind=t.kind, value=t.value, suffix=t.suffix)
        if t.kind == "lifetime":
            self.i += 1
            self.expect(":")
            e = self.primary()
            e.label = t.text
            return e
        if self.eat("("):
            old, self.ns = self.ns, False
            items = []
            trailing = True
            while not self.eat(")"):
                items.append(self.assign())
                trailing = self.eat(",")
                if not trailing:
                    self.expect(")")
                    break
            self.ns = old
            if len(items) == 1 and not trailing:
                items[0].paren = True
                return N("Paren", line, e=items[0])
            return N("Tuple", line, items=items)
        if self.eat("["):
            old, self.ns = self.ns, False
            items = []
            while not self.eat("]"):
                items.append(self.assign())
                if self.eat(";"):
                    n = self.assign()
                    self.expect("]")
                    self.ns = old
                    return N("Repeat", line, e=items[0], n=n)
                if not self.at("]"):
                    self.expect(",")
            self.ns = old
            return N("Array", line, items=items)
        if self.at("{"):
            return self.block()
        if self.eat("if"):
            c = self.cond()
            then = self.block()
            els = None
            if self.eat("else"):
                els = self.primary() if self.at("if") else self.block()
            return N("If", line, cond=c, then=then, els=els)
        if self.eat("match"):
            scrut = self.expr(no_struct=True)
            self.expect("{")
            arms = []
            while not self.eat("}"):
                self.attributes()
                al = self.tok.line
                pat = self.pattern()
                guard = self.expr() if self.eat("if") else None
                self.expect("=>")
                old, self.ns = self.ns, False
                body = self.assign(stmt=self.at("{"))
                self.ns = old
                arms.append(N("Arm", al, pat=pat, guard=guard, body=body))
                if not self.eat(",") and not self.at("}") and body.k != "Block":
                    self.err("expected ','")
            return N("Match", line, e=scrut, arms=arms)
        if self.eat("while"):
            c = self.cond()
            return N("While", line, cond=c, body=self.block())
        if self.eat("loop"):
            return N("Loop", line, body=self.block())
        if self.eat("for"):
            pat = self.pattern()
            self.expect("in")
            it = self.expr(no_struct=True)
            return N("For", line, pat=pat, iter=it, body=self.block())
        if self.at("return"):
            self.i += 1
            e = self.assign() if self.starts_expr() else None
            return N("Return", line, e=e)
        if self.at("break"):
            self.i += 1
            if self.tok.kind == "lifetime":
                self.i += 1
            e = self.assign() if self.starts_expr() else None
            return N("Break", line, e=e)
        if self.at("continue"):
            self.i += 1
            if self.tok.kind == "lifetime":
                self.i += 1
            return N("Continue", line)
        if self.at("|") or self.at("||") or self.at("move"):
            mv = self.eat("move")
            params = []
            if not self.eat("||"):
                self.expect("|")
                while not self.eat("|"):
                    p = self.pattern_single()
                    ty = self.type() if self.eat(":") else None
                    params.append(N("CParam", p.line, pat=p, ty=ty))
                    if not self.at("|"):
                        self.expect(",")
            ret = None
            if self.eat("->"):
                ret = self.type()
                body = self.block()
            else:
                body = self.assign()
            return N("Closure", line, move=mv, params=params, ret=ret, body=body)
        if self.at("true") or self.at("false"):
            self.i += 1
            return N("Lit", line, kind="bool", value=t.text == "true", suffix=None)
        path = self.expr_path()
        if self.at("!") and self.peek().text in ("(", "[", "{"):
            self.i += 1
            return self.macro(path, line)
        if self.at("{") and not self.ns:
            self.i += 1
            fields, base = [], None
            while not self.eat("}"):
                if self.eat(".."):
                    base = self.expr()
                    self.expect("}")
                    break
                fl = self.tok.line
                name = self.ident()
                if self.eat(":"):
                    fields.append((name, self.expr(), False))
                else:
                    fields.append((name, N("Path", fl, segs=[N("Seg", fl, name=name, args=None)]), True))
                if not self.at("}"):
                    self.expect(",")
            return N("StructLit", line, path=path, fields=fields, base=base)
        return path

    def macro(self, path, line):
        name = path.segs[-1].name
        open_ = self.tok.text
        close = {"(": ")", "[": "]", "{": "}"}[open_]
        self.i += 1
        if name == "json":
            depth = 1
            while depth:
                token = self.tok
                if token.kind == "eof":
                    self.err("unterminated json! invocation")
                if token.kind == "punct" and token.text in "([{":
                    depth += 1
                elif token.kind == "punct" and token.text in ")]}":
                    depth -= 1
                self.i += 1
            return N("Macro", line, name=name, args=[], named={})
        if name == "matches":
            old, self.ns = self.ns, False
            e = self.assign()
            self.expect(",")
            pat = self.pattern()
            guard = self.expr() if self.eat("if") else None
            self.eat(",")
            self.expect(close)
            self.ns = old
            return N("Macro", line, name=name, args=[e], pat=pat, guard=guard)
        if name == "vec":
            old, self.ns = self.ns, False
            items = []
            while not self.eat(close):
                items.append(self.assign())
                if self.eat(";"):
                    n = self.assign()
                    self.expect(close)
                    self.ns = old
                    return N("Macro", line, name="vec_repeat", args=[items[0], n])
                if not self.at(close):
                    self.expect(",")
            self.ns = old
            return N("Macro", line, name="vec", args=items)
        args, named = [], {}
        old, self.ns = self.ns, False
        while not self.eat(close):
            if self.tok.kind == "ident" and self.peek().text == "=" and self.peek().kind == "punct" and self.tok.text not in KEYWORDS:
                key = self.ident()
                self.expect("=")
                named[key] = self.assign()
            else:
                args.append(self.assign())
            if not self.at(close):
                self.expect(",")
        self.ns = old
        return N("Macro", line, name=name, args=args, named=named)

def parse_attr(toks, line, inner):
    p = Parser.__new__(Parser)
    p.name, p.t, p.i, p.ns = "<attr>", list(toks) + [Tok("eof", "", None, line, 0)], 0, False
    def meta():
        segs = []
        while True:
            t = p.tok
            if t.kind != "ident":
                p.err("bad attribute")
            p.i += 1
            segs.append(t.text)
            if not p.eat("::"):
                break
        name = "::".join(segs)
        if p.eat("="):
            if p.tok.kind in ("str", "int") or p.at("true") or p.at("false"):
                v = p.primary()
                return (name, "value", v.value)
            return (name, "expr", p.expr())
        if p.eat("("):
            items = []
            while not p.eat(")"):
                if p.tok.kind == "str":
                    items.append((p.tok.value, "lit", None)); p.i += 1
                else:
                    items.append(meta())
                if not p.at(")"):
                    p.expect(",")
            return (name, "list", items)
        return (name, "word", None)
    name, kind, val = meta()
    if p.tok.kind != "eof":
        p.err("trailing attribute tokens")
    return N("Attr", line, name=name, kind=kind, value=val, inner=inner)

def parse_file(path):
    return Parser(open(path, encoding="utf-8").read(), path).file()

if __name__ == "__main__":
    import sys
    for f in sys.argv[1:]:
        parse_file(f)
        print("ok", f)
