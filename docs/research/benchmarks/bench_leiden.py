import numpy as np, time, sys, psutil, os
import graspologic_native as gn
pass
rng=np.random.default_rng(0)
def planted(n,k,pin,pout_edges):
    # planted partition: k blocks; edges mostly inside blocks
    blk=rng.integers(0,k,n); M=pin
    src=rng.integers(0,n,M)
    # choose dst within same block with prob 0.9
    order=np.argsort(blk); inv={}
    members=[np.where(blk==b)[0] for b in range(k)]
    dst=np.empty(M,dtype=np.int64)
    same=rng.random(M)<0.9
    for i in np.where(same)[0][:0]: pass
    for b in range(k):
        idx=np.where(same&(blk[src]==b))[0]
        dst[idx]=rng.choice(members[b],len(idx))
    idx=np.where(~same)[0]; dst[idx]=rng.integers(0,n,len(idx))
    return src,dst,blk
for n,k,M in [(20_000,100,200_000),(100_000,500,1_000_000)]:
    src,dst,blk=planted(n,k,M,0)
    edges=[(str(a),str(b),1.0) for a,b in zip(src.tolist(),dst.tolist()) if a!=b]
    for use_mod,res in [(True,1.0),(False,0.05),(False,0.01)]:
        t=time.time()
        try:
            q,parts=gn.leiden(edges=edges,resolution=res,randomness=0.001,iterations=3,use_modularity=use_mod,seed=1,trials=1)
        except Exception as e:
            print("ERR",e); continue
        ncomm=len(set(parts.values()))
        print(f"n={n} m={len(edges)} modularity={use_mod} res={res} -> quality={q:.4f} communities={ncomm} time={time.time()-t:.1f}s rss={psutil.Process().memory_info().rss/1e6:.0f}MB")
    del edges
