import sys, time, json
import numpy as np
which = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 50
base = ("Retrieval augmented generation combines a search step with a language model so that answers are grounded in "
        "documents the system has indexed. Documents are split into chunks, each chunk is converted into a dense vector "
        "by an embedding model, and the vectors are stored in an index that supports approximate nearest neighbour search. "
        "At query time the question is embedded, the closest chunks are retrieved, optionally reranked by a cross encoder, "
        "and then passed to the generator together with the question. Quality depends on chunk size and domain. ")
words = base.split()
rng = np.random.default_rng(1)
docs = [" ".join((words * 3)[int(s):int(s) + 110]) for s in rng.integers(0, 20, N)]
q = "How does a reranker improve retrieval augmented generation quality?"
res = {"model": which, "n_candidates": N}
if which.startswith("fr:"):
    from flashrank import Ranker, RerankRequest
    r = Ranker(model_name=which[3:])
    passages = [{"id": i, "text": d} for i, d in enumerate(docs)]
    r.rerank(RerankRequest(query=q, passages=passages[:5]))
    t = time.perf_counter(); r.rerank(RerankRequest(query=q, passages=passages)); dt = time.perf_counter() - t
elif which.startswith("fe:"):
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    r = TextCrossEncoder(model_name=which[3:], threads=4)
    list(r.rerank(q, docs[:5]))
    t = time.perf_counter(); list(r.rerank(q, docs)); dt = time.perf_counter() - t
else:
    from sentence_transformers import CrossEncoder
    import torch
    torch.set_num_threads(4)
    kw = {}
    name = which.split(":", 1)[1]
    if which.startswith("ceonnx:"): kw["backend"] = "onnx"
    r = CrossEncoder(name, device="cpu", trust_remote_code=False, max_length=512, **kw)
    r.predict([(q, d) for d in docs[:4]])
    t = time.perf_counter(); r.predict([(q, d) for d in docs], batch_size=16); dt = time.perf_counter() - t
res["seconds_for_batch"] = round(dt, 2)
res["ms_per_pair"] = round(1000 * dt / N, 1)
print(json.dumps(res))
