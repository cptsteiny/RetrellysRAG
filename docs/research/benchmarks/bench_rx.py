import rustworkx as rx, numpy as np, time, os, psutil, inspect
print(rx.__version__); print(rx.pagerank.__doc__[:900] if rx.pagerank.__doc__ else None)
rng=np.random.default_rng(1); N=1_000_000; M=5_000_000
t=time.time(); g=rx.PyDiGraph(); g.add_nodes_from(range(N))
src=rng.integers(0,N,M); dst=(rng.pareto(1.5,M)*N/50).astype(np.int64)%N
g.add_edges_from_no_data(list(zip(src.tolist(),dst.tolist())))
print("build",time.time()-t,"rss",psutil.Process().memory_info().rss/1e6)
try:
    t=time.time(); pr=rx.pagerank(g,alpha=0.85,personalization={0:1.0},tol=1e-6,max_iter=100); print("rx.pagerank personalized",time.time()-t)
except Exception as e: print("ERR",e)
t=time.time(); pr=rx.pagerank(g); print("rx.pagerank global",time.time()-t)
