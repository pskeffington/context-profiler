import sys, collections
from rparser import *
meth=collections.Counter(); paths=collections.Counter(); macros=collections.Counter()
def walk(x):
    if isinstance(x,N):
        if x.k=="MethodCall": meth[x.name]+=1
        if x.k in("Path",): 
            if len(x.segs)>1: paths["::".join(s.name for s in x.segs)]+=1
        if x.k=="Macro": macros[x.name]+=1
        for a,v in x.__dict__.items():
            if a not in("k","line","attrs"): walk(v)
    elif isinstance(x,(list,tuple)):
        for y in x: walk(y)
    elif isinstance(x,dict):
        for y in x.values(): walk(y)
for f in sys.argv[1:]: walk(parse_file(f))
print(sorted(meth)); print(); print(sorted(p for p in paths)); print(); print(macros)
