import numpy as np, scipy.sparse as sp, time, os, sys
import psutil
def rss(): return psutil.Process(os.getpid()).memory_info().rss/1e6
rng=np.random.default_rng(0)
N=int(sys.argv[1]); deg=int(sys.argv[2])
M=N*deg
# power-law-ish targets
src=rng.integers(0,N,M); dst=(rng.pareto(1.5,M)*N/50).astype(np.int64)%N
t=time.time()
A=sp.csr_matrix((np.ones(M,dtype=np.float32),(src,dst)),shape=(N,N)); A.sum_duplicates()
print(f"N={N} edges={A.nnz} build_csr={time.time()-t:.2f}s rss={rss():.0f}MB")
out=np.asarray(A.sum(1)).ravel(); inv=np.where(out>0,1/np.maximum(out,1),0).astype(np.float32)
P=(sp.diags(inv)@A).T.tocsr()   # column-stochastic transpose
dangling=(out==0)
def ppr(seeds,alpha=0.85,tol=1e-6,maxit=100):
    s=np.zeros(N,dtype=np.float32); s[seeds]=1/len(seeds)
    x=s.copy()
    for i in range(maxit):
        xn=alpha*(P@x + x[dangling].sum()*s)+(1-alpha)*s
        d=np.abs(xn-x).sum(); x=xn
        if d<tol: break
    return x,i+1
for k in (1,5):
    t=time.time(); x,it=ppr(list(rng.integers(0,N,k))); dt=time.time()-t
    print(f"power-iter seeds={k} iters={it} total={dt*1000:.0f}ms per_iter={dt/it*1000:.0f}ms")
# loose tolerance (retrieval-grade)
t=time.time(); x,it=ppr(list(rng.integers(0,N,5)),tol=1e-3); print(f"tol1e-3 iters={it} {1000*(time.time()-t):.0f}ms")
# forward push (Andersen) approximate PPR, sparse
import heapq
indptr=A.indptr; indices=A.indices
def push(seed,alpha=0.15,eps=1e-6):
    p={}; r={seed:1.0}; q=[seed]; pushes=0
    while q:
        u=q.pop()
        ru=r.get(u,0); du=indptr[u+1]-indptr[u]
        if ru< eps*max(du,1): continue
        pushes+=1
        p[u]=p.get(u,0)+alpha*ru; r[u]=0
        if du==0: continue
        share=(1-alpha)*ru/du
        for v in indices[indptr[u]:indptr[u+1]]:
            rv=r.get(v,0)+share; r[v]=rv
            dv=indptr[v+1]-indptr[v]
            if rv>=eps*max(dv,1): q.append(v)
    return p,pushes
for eps in (1e-4,1e-5,1e-6):
    t=time.time(); p,pu=push(int(rng.integers(0,N)),eps=eps); print(f"forward-push eps={eps} pushes={pu} nz={len(p)} {1000*(time.time()-t):.0f}ms")
print("rss end",rss())
