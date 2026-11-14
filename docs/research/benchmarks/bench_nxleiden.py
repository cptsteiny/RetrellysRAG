import networkx as nx, numpy as np, time
rng=np.random.default_rng(0)
n,k,M=20000,100,200000
blk=rng.integers(0,k,n); members=[np.where(blk==b)[0] for b in range(k)]
src=rng.integers(0,n,M); same=rng.random(M)<0.9; dst=rng.integers(0,n,M)
for b in range(k):
    idx=np.where(same&(blk[src]==b))[0]; dst[idx]=rng.choice(members[b],len(idx))
G=nx.Graph(); G.add_edges_from((int(a),int(b)) for a,b in zip(src,dst) if a!=b)
print("nodes",G.number_of_nodes(),"edges",G.number_of_edges())
for res in (0.01,0.05):
    t=time.time(); c=nx.community.leiden_communities(G,metric="cpm",resolution=res,seed=1); print(f"networkx leiden CPM res={res}: {len(c)} communities {time.time()-t:.1f}s",flush=True)
