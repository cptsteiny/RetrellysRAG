import multiprocessing as mp, os, sys, time, shutil, tempfile, traceback
import numpy as np
D=64
def lance_writer(path,n,q):
    try:
        import lancedb
        db=lancedb.connect(path)
        for i in range(n):
            vecs=np.random.rand(100,D).astype('float32')
            rows=[{"id":int(os.getpid()*1000+i*100+j),"vector":vecs[j].tolist(),"w":os.getpid()} for j in range(100)]
            try:
                t=db.open_table("t")
            except Exception:
                try: t=db.create_table("t",data=rows); continue
                except Exception as e: t=db.open_table("t")
            for attempt in range(8):
                try: t.add(rows); break
                except Exception as e:
                    if attempt==7: q.put(("writer-fail",str(e)[:200]))
                    time.sleep(0.05)
        q.put(("writer-done",os.getpid()))
    except Exception as e: q.put(("writer-exc",repr(e)[:300]))
def lance_reader(path,secs,q):
    import lancedb
    ok=err=0;errs=set(); t0=time.time()
    while time.time()-t0<secs:
        try:
            db=lancedb.connect(path); t=db.open_table("t"); c=t.count_rows(); r=t.search(np.random.rand(D).astype('float32')).limit(5).to_list(); ok+=1
        except Exception as e:
            err+=1; errs.add(str(e)[:120])
        time.sleep(0.01)
    q.put(("reader",ok,err,list(errs)[:3]))
def sqlite_writer(path,n,q):
    import sqlite3
    c=sqlite3.connect(path,timeout=30); c.execute("pragma journal_mode=wal"); c.execute("pragma synchronous=normal")
    c.execute("create table if not exists t(id integer primary key, w int, v blob)")
    busy=0
    for i in range(n):
        try:
            with c: c.executemany("insert into t(w,v) values(?,?)",[(os.getpid(),os.urandom(256)) for _ in range(100)])
        except Exception as e: busy+=1
    q.put(("sq-writer",os.getpid(),busy))
def sqlite_reader(path,secs,q):
    import sqlite3
    c=sqlite3.connect(path,timeout=30); ok=err=0;t0=time.time()
    while time.time()-t0<secs:
        try: c.execute("select count(*) from t").fetchone(); ok+=1
        except Exception as e: err+=1
    q.put(("sq-reader",ok,err))
def duck_open(path,mode,q):
    import duckdb
    try:
        c=duckdb.connect(path,read_only=(mode=="ro")); c.execute("select 1"); time.sleep(3); q.put((f"duck-{mode}","ok"))
    except Exception as e: q.put((f"duck-{mode}","ERR "+str(e)[:160]))
def qdrant_open(path,q):
    try:
        from qdrant_client import QdrantClient
        c=QdrantClient(path=path); time.sleep(3); q.put(("qdrant","ok"))
    except Exception as e: q.put(("qdrant","ERR "+str(e)[:200]))
def chroma_writer(path,n,q):
    try:
        import chromadb
        c=chromadb.PersistentClient(path=path); col=c.get_or_create_collection("col1")
        for i in range(n):
            col.add(ids=[f"{os.getpid()}-{i}-{j}" for j in range(50)],embeddings=np.random.rand(50,D).astype('float32').tolist())
        q.put(("chroma-writer-done",os.getpid()))
    except Exception as e: q.put(("chroma-writer-ERR",repr(e)[:250]))
def drain(q,n,timeout=120):
    out=[]
    for _ in range(n):
        try: out.append(q.get(timeout=timeout))
        except Exception: out.append("timeout")
    return out
if __name__=="__main__":
    which=sys.argv[1]; base=tempfile.mkdtemp(prefix="mp_")
    q=mp.Queue()
    if which=="lance":
        p=os.path.join(base,"lance"); import lancedb; lancedb.connect(p).create_table("t",data=[{"id":0,"vector":[0.0]*D,"w":0}])
        ws=[mp.Process(target=lance_writer,args=(p,15,q)) for _ in range(3)]
        rs=[mp.Process(target=lance_reader,args=(p,20,q)) for _ in range(2)]
        t=time.time(); [x.start() for x in ws+rs]; res=drain(q,5); [x.join() for x in ws+rs]
        import lancedb; print("lance rows",lancedb.connect(p).open_table("t").count_rows(),"expected",1+3*15*100, f"{time.time()-t:.1f}s")
        print(*res,sep="\n")
    if which=="sqlite":
        p=os.path.join(base,"s.db")
        ws=[mp.Process(target=sqlite_writer,args=(p,100,q)) for _ in range(3)]; rs=[mp.Process(target=sqlite_reader,args=(p,8,q)) for _ in range(3)]
        t=time.time(); [x.start() for x in ws]; time.sleep(0.5); [x.start() for x in rs]; res=drain(q,6); [x.join() for x in ws+rs]
        import sqlite3; print("sqlite rows",sqlite3.connect(p).execute("select count(*) from t").fetchone(),"expected",3*100*100,f"{time.time()-t:.1f}s"); print(*res,sep="\n")
    if which=="duck":
        p=os.path.join(base,"d.duckdb"); import duckdb; duckdb.connect(p).execute("create table t(a int)")
        ps=[mp.Process(target=duck_open,args=(p,"rw",q))]; ps[0].start(); time.sleep(1)
        ps+= [mp.Process(target=duck_open,args=(p,"ro",q)), mp.Process(target=duck_open,args=(p,"rw",q))]; [x.start() for x in ps[1:]]
        print(*drain(q,3),sep="\n")
        [x.join() for x in ps]
    if which=="qdrant":
        p=os.path.join(base,"q"); ps=[mp.Process(target=qdrant_open,args=(p,q)) for _ in range(2)]
        ps[0].start(); time.sleep(2); ps[1].start(); print(*drain(q,2),sep="\n"); [x.join() for x in ps]
    if which=="chroma":
        p=os.path.join(base,"col1"); import chromadb; chromadb.PersistentClient(path=p).get_or_create_collection("col1")
        ws=[mp.Process(target=chroma_writer,args=(p,10,q)) for _ in range(3)]
        t=time.time(); [x.start() for x in ws]; res=drain(q,3,180); [x.join() for x in ws]
        c=chromadb.PersistentClient(path=p); print("chroma count",c.get_collection("col1").count(),"expected",3*10*50,f"{time.time()-t:.1f}s"); print(*res,sep="\n")
    shutil.rmtree(base,ignore_errors=True)
