import sqlite3, os, re, time, glob, random
root=r"C:\Python314\Lib"
files=glob.glob(root+"/**/*.py",recursive=True)
chunks=[]
for f in files:
    try: lines=open(f,encoding="utf8",errors="ignore").read().split("\n")
    except: continue
    for i in range(0,len(lines),30):
        t="\n".join(lines[i:i+30])
        if len(t)>80: chunks.append((f,i+1,i+30,t))
print("files",len(files),"chunks",len(chunks),"MB text",sum(len(c[3]) for c in chunks)/1e6)
camel=re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
def split_ident(text):
    out=[]
    for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*",text):
        parts=[p for p in re.split(r"_+",w) if p]
        sub=[]
        for p in parts: sub+=camel.split(p)
        if len(sub)>1: out+= [s.lower() for s in sub if s]
    return " ".join(out)
t=time.time(); ids=[split_ident(c[3]) for c in chunks]; print(f"identifier split {time.time()-t:.1f}s")
def build(name,ddl,rows):
    p=f"fts_{name}.db"
    if os.path.exists(p): os.remove(p)
    c=sqlite3.connect(p); c.execute("pragma journal_mode=wal"); c.execute(ddl)
    t=time.time()
    with c: c.executemany(f"insert into t values ({','.join('?'*len(rows[0]))})",rows)
    c.execute("insert into t(t) values('optimize')"); c.commit()
    bt=time.time()-t; c.execute("pragma wal_checkpoint(truncate)"); sz=os.path.getsize(p)/1e6
    return c,bt,sz
def q(c,sql,args,n=30):
    lat=[]
    for _ in range(n):
        t=time.time(); r=c.execute(sql,args).fetchall(); lat.append(time.time()-t)
    lat.sort(); return lat[len(lat)//2]*1000,len(r)
raw=[(c[3],) for c in chunks]
c,bt,sz=build("uni","create virtual table t using fts5(body, tokenize=\"unicode61 remove_diacritics 2 tokenchars '_'\")",raw)
print(f"unicode61 tokenchars _ : build {bt:.1f}s size {sz:.0f}MB"); print("  q 'json_decoder' ",q(c,"select rowid from t where t match ? order by bm25(t) limit 10",("json_decoder",)))
print("  q 'decoder' (camel/snake part, expects fewer hits)",q(c,"select rowid from t where t match ? order by bm25(t) limit 10",("decoder",)))
c,bt,sz=build("uni2","create virtual table t using fts5(body, ident, tokenize=\"unicode61 remove_diacritics 2 tokenchars '_'\")",[(c_[3],i) for c_,i in zip(chunks,ids)])
print(f"unicode61 + ident-split column: build {bt:.1f}s size {sz:.0f}MB")
print("  q 'decoder' bm25(body 1, ident 0.5)",q(c,"select rowid from t where t match ? order by bm25(t,1.0,0.5) limit 10",("decoder",)))
print("  q 'json decoder' ",q(c,"select rowid from t where t match ? order by bm25(t,1.0,0.5) limit 10",("json decoder",)))
c,bt,sz=build("tri","create virtual table t using fts5(body, tokenize='trigram')",raw)
print(f"trigram: build {bt:.1f}s size {sz:.0f}MB"); print("  q 'decoder'",q(c,"select rowid from t where t match ? order by bm25(t) limit 10",("decoder",)))
print("  q LIKE '%JSONDecodeError%'",q(c,"select rowid from t where body like ? limit 10",("%JSONDecodeError%",)))
c,bt,sz=build("tri_d","create virtual table t using fts5(body, tokenize='trigram', detail=none)",raw)
print(f"trigram detail=none: build {bt:.1f}s size {sz:.0f}MB")
for f in glob.glob("fts_*.db*"): os.remove(f)
