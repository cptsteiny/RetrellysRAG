import numpy as np, time, os, inspect
from usearch.index import Index
idx=Index(ndim=64,metric="cos",dtype="f32")
X=np.random.rand(2000,64).astype('float32'); idx.add(np.arange(2000),X)
print("len",len(idx))
r=idx.remove(np.arange(0,1000)); print("removed",r,"len",len(idx))
m=idx.search(X[5],5); print("deleted key 5 still returned?", 5 in list(m.keys), list(m.keys))
print("search sig:", inspect.signature(idx.search))
print([n for n in dir(idx) if not n.startswith('_')])
idx.save("t.usearch"); i2=Index.restore("t.usearch",view=True)
try: i2.add(5000,X[0]); print("add on view ok?")
except Exception as e: print("add on view mode err:", str(e)[:100])
