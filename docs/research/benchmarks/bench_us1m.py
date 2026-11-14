import numpy as np, time, os, psutil, tempfile
from usearch.index import Index
D=384; N=1_000_000; NQ=20
rng=np.random.default_rng(0)
C=rng.normal(size=(2000,D)).astype('float32'); a=rng.integers(0,2000,N)
X=C[a]+0.6*rng.normal(size=(N,D)).astype('float32'); X/=np.linalg.norm(X,axis=1,keepdims=True)
Q=X[rng.integers(0,N,NQ)]+0.05*rng.normal(size=(NQ,D)).astype('float32'); Q/=np.linalg.norm(Q,axis=1,keepdims=True)
gt=np.argsort(-(Q@X.T),axis=1)[:,:10]
rss=lambda: psutil.Process().memory_info().rss/1e6
idx=Index(ndim=D,metric="cos",dtype="f16",connectivity=32,expansion_add=200,expansion_search=64)
t=time.time(); idx.add(np.arange(N),X); print(f"usearch f16 M=32 efadd=200 build {time.time()-t:.0f}s rss={rss():.0f}MB mem_usage={idx.memory_usage/1e6:.0f}MB",flush=True)
del X
for ef in (64,128,256,512):
    idx.expansion_search=ef; lat=[]; rc=[]
    for i in range(NQ):
        t=time.time(); m=idx.search(Q[i],10); lat.append(time.time()-t); rc.append(len(set(m.keys.tolist())&set(gt[i]))/10)
    print(f"  ef_search={ef}: p50 {np.median(lat)*1000:.2f} ms p95 {np.percentile(lat,95)*1000:.2f} ms recall@10 {np.mean(rc):.3f}",flush=True)
