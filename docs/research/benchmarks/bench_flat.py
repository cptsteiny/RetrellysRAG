import numpy as np, time, os, tempfile
D=384; N=1_000_000
rng=np.random.default_rng(0)
X=rng.normal(size=(N,D)).astype('float32'); X/=np.linalg.norm(X,axis=1,keepdims=True)
d=tempfile.mkdtemp(); p32=os.path.join(d,"v32.bin"); p16=os.path.join(d,"v16.bin"); p8=os.path.join(d,"v8.bin")
X.tofile(p32); X.astype('float16').tofile(p16); (X*127).astype('int8').tofile(p8)
q=X[123]+0.01
def topk(scores,k=10):
    i=np.argpartition(-scores,k)[:k]; return i[np.argsort(-scores[i])]
def run(name,f,reps=7):
    ts=[]
    for _ in range(reps):
        t=time.time(); r=f(); ts.append(time.time()-t)
    print(f"{name}: p50 {np.median(ts)*1000:.0f} ms (min {min(ts)*1000:.0f})",flush=True); return r
del X
m32=np.memmap(p32,dtype='float32',mode='r',shape=(N,D))
run("float32 memmap matvec (1.5GB, page-cache warm)",lambda: topk(m32@q))
m16=np.memmap(p16,dtype='float16',mode='r',shape=(N,D))
def f16():
    out=np.empty(N,dtype='float32')
    for s in range(0,N,50000): out[s:s+50000]=m16[s:s+50000].astype('float32')@q
    return topk(out)
run("float16 memmap, chunked convert->matvec (0.77GB)",f16)
m8=np.memmap(p8,dtype='int8',mode='r',shape=(N,D)); q8=(q*127).astype('float32')
def i8():
    out=np.empty(N,dtype='float32')
    for s in range(0,N,50000): out[s:s+50000]=m8[s:s+50000].astype('float32')@q8
    return topk(out)
run("int8 memmap, chunked convert->matvec (0.38GB)",i8)
Q=np.stack([q]*8)
run("float32 memmap 8-query batch matmul",lambda: topk((m32@Q.T)[:,0]),5)
import shutil; del m32,m16,m8; shutil.rmtree(d,ignore_errors=True)
