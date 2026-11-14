import numpy as np, time, os, sys, shutil, sqlite3, psutil, tempfile
D=384; N=int(sys.argv[1]); NQ=int(os.environ.get("NQ","50"))
rng=np.random.default_rng(0)
def rss(): return psutil.Process().memory_info().rss/1e6
def make(n):
    C=rng.normal(size=(2000,D)).astype('float32')
    a=rng.integers(0,2000,n); X=C[a]+0.6*rng.normal(size=(n,D)).astype('float32')
    X/=np.linalg.norm(X,axis=1,keepdims=True); return X
t=time.time(); X=make(N); Q=X[rng.integers(0,N,NQ)]+0.05*rng.normal(size=(NQ,D)).astype('float32'); Q/=np.linalg.norm(Q,axis=1,keepdims=True)
print(f"data N={N} D={D} gen {time.time()-t:.1f}s rss={rss():.0f}MB",flush=True)
t=time.time(); S=Q@X.T; gt=np.argsort(-S,axis=1)[:,:10]; print(f"numpy brute force (matmul, all {NQ} queries) {time.time()-t:.2f}s => {(time.time()-t)/NQ*1000:.0f} ms/query (batched)",flush=True); del S
def recall(ids): return np.mean([len(set(ids[i][:10])&set(gt[i]))/10 for i in range(NQ)])
base=tempfile.mkdtemp(prefix="vb_")
# --- sqlite-vec
import sqlite_vec
for kind in ("float32","int8","bit"):
    p=os.path.join(base,f"v_{kind}.db"); c=sqlite3.connect(p); c.enable_load_extension(True); sqlite_vec.load(c)
    c.execute("pragma journal_mode=wal"); c.execute("pragma synchronous=normal")
    col={"float32":f"v float[{D}] distance_metric=cosine","int8":f"v int8[{D}]","bit":f"v bit[{D}]"}[kind]
    c.execute(f"create virtual table t using vec0(id integer primary key, {col})")
    if kind=="int8": Xk=np.clip(np.round(X*127/np.abs(X).max()),-127,127).astype('int8'); Qk=np.clip(np.round(Q*127/np.abs(X).max()),-127,127).astype('int8')
    elif kind=="bit": Xk=np.packbits(X>0,axis=1); Qk=np.packbits(Q>0,axis=1)
    else: Xk=X; Qk=Q
    t=time.time()
    for s in range(0,N,10000):
        rows=[(int(i),Xk[i].tobytes()) if kind!="int8" else (int(i),sqlite_vec.serialize_int8(Xk[i].tolist())) for i in range(s,min(s+10000,N))]
        with c:
            if kind=="int8": c.executemany("insert into t(id,v) values (?,vec_int8(?))",rows)
            elif kind=="bit": c.executemany("insert into t(id,v) values (?,vec_bit(?))",rows)
            else: c.executemany("insert into t(id,v) values (?,?)",rows)
    ti=time.time()-t
    lat=[];ids=[]
    for i in range(NQ):
        t=time.time()
        if kind=="int8": r=c.execute("select id from t where v match vec_int8(?) and k=10",(Qk[i].tobytes(),)).fetchall()
        elif kind=="bit": r=c.execute("select id from t where v match vec_bit(?) and k=10",(Qk[i].tobytes(),)).fetchall()
        else: r=c.execute("select id from t where v match ? and k=10",(Qk[i].tobytes(),)).fetchall()
        lat.append(time.time()-t); ids.append([x[0] for x in r])
    c.close(); sz=sum(os.path.getsize(os.path.join(base,f)) for f in os.listdir(base) if f.startswith(f"v_{kind}"))/1e6
    print(f"sqlite-vec {kind}: insert {ti:.0f}s ({N/ti:.0f}/s) file={sz:.0f}MB query p50={np.median(lat)*1000:.0f}ms p95={np.percentile(lat,95)*1000:.0f}ms recall@10={recall(ids):.3f}",flush=True)
    os.remove(p)
# --- usearch HNSW
from usearch.index import Index
for dtype in os.environ.get("UDT","f32,i8").split(","):
    idx=Index(ndim=D,metric="cos",dtype=dtype,connectivity=16,expansion_add=128,expansion_search=64)
    t=time.time(); idx.add(np.arange(N),X); tb=time.time()-t
    lat=[];ids=[]
    for i in range(NQ):
        t=time.time(); m=idx.search(Q[i],10); lat.append(time.time()-t); ids.append(list(m.keys))
    pth=os.path.join(base,f"u_{dtype}.usearch"); idx.save(pth)
    print(f"usearch HNSW {dtype}: build {tb:.0f}s ({N/tb:.0f}/s) file={os.path.getsize(pth)/1e6:.0f}MB rss={rss():.0f}MB query p50={np.median(lat)*1000:.2f}ms recall@10={recall(ids):.3f}",flush=True)
    # view mode (mmap) load
    v=Index.restore(pth,view=True); lat=[]; ids=[]
    for i in range(NQ):
        t=time.time(); m=v.search(Q[i],10); lat.append(time.time()-t); ids.append(list(m.keys))
    print(f"   usearch view(mmap) query p50={np.median(lat)*1000:.2f}ms recall={recall(ids):.3f}",flush=True); del v, idx
# --- lancedb
import lancedb, pyarrow as pa
db=lancedb.connect(os.path.join(base,"lance"))
t=time.time()
tbl=pa.table({"id":np.arange(N),"vector":pa.FixedSizeListArray.from_arrays(pa.array(X.ravel(),type=pa.float32()),D)})
T=db.create_table("t",data=tbl); print(f"lancedb create {time.time()-t:.0f}s",flush=True)
def lsearch(T,nprobes=None,refine=None):
    lat=[];ids=[]
    for i in range(NQ):
        t=time.time(); q=T.search(Q[i]).metric("cosine").limit(10)
        if nprobes: q=q.nprobes(nprobes)
        if refine: q=q.refine_factor(refine)
        r=q.to_arrow()["id"].to_pylist(); lat.append(time.time()-t); ids.append(r)
    return np.median(lat)*1000,np.percentile(lat,95)*1000,recall(ids)
p50,p95,rc=lsearch(T); print(f"lancedb flat (no index): p50={p50:.0f}ms p95={p95:.0f}ms recall={rc:.3f}",flush=True)
def dsize(p): return sum(os.path.getsize(os.path.join(r,f)) for r,_,fs in os.walk(p) for f in fs)/1e6
for name,kw in [("IVF_PQ",dict(index_type="IVF_PQ",metric="cosine",num_partitions=1024,num_sub_vectors=48)),("IVF_HNSW_SQ",dict(index_type="IVF_HNSW_SQ",metric="cosine",num_partitions=256))]:
    t=time.time()
    try:
        T.create_index(vector_column_name="vector",replace=True,**kw); tb=time.time()-t
        p50,p95,rc=lsearch(T,nprobes=20,refine=10 if name=="IVF_PQ" else None)
        print(f"lancedb {name}: build {tb:.0f}s dir={dsize(os.path.join(base,'lance')):.0f}MB query p50={p50:.0f}ms p95={p95:.0f}ms recall={rc:.3f} rss={rss():.0f}MB",flush=True)
    except Exception as e: print("lancedb",name,"ERR",str(e)[:200],flush=True)
shutil.rmtree(base,ignore_errors=True)
