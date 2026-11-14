import sys, time, json, os, platform
import numpy as np
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# synthetic but realistic English passages, ~110-130 words (~150-180 tokens)
base = ("Retrieval augmented generation combines a search step with a language model so that answers are grounded in "
        "documents the system has indexed. Documents are split into chunks, each chunk is converted into a dense vector "
        "by an embedding model, and the vectors are stored in an index that supports approximate nearest neighbour search. "
        "At query time the question is embedded, the closest chunks are retrieved, optionally reranked by a cross encoder, "
        "and then passed to the generator together with the question. Quality depends on chunk size, the embedding model, "
        "hybrid lexical matching, and how well the reranker orders the final candidates for the specific domain at hand. ")
rng = np.random.default_rng(0)
words = base.split()
docs = []
for i in range(256):
    k = rng.integers(95, 125)
    start = rng.integers(0, len(words) - 5)
    seq = (words * 3)[start:start + k]
    docs.append(f"Doc {i}: " + " ".join(seq))

which = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 128
res = {"model": which, "n_docs": n}

def timeit(fn, warm=8):
    fn(docs[:warm])
    t = time.perf_counter()
    out = fn(docs[:n])
    dt = time.perf_counter() - t
    return dt, out

if which.startswith("fe:"):
    from fastembed import TextEmbedding
    name = which[3:]
    t0 = time.perf_counter()
    m = TextEmbedding(model_name=name, threads=4)
    res["load_s"] = round(time.perf_counter() - t0, 1)
    dt, out = timeit(lambda d: list(m.embed(d, batch_size=32)))
    res["dim"] = len(out[0])
elif which.startswith("m2v:"):
    from model2vec import StaticModel
    t0 = time.perf_counter()
    m = StaticModel.from_pretrained(which[4:])
    res["load_s"] = round(time.perf_counter() - t0, 1)
    dt, out = timeit(lambda d: m.encode(d))
    res["dim"] = int(out.shape[1])
elif which.startswith("st:") or which.startswith("stonnx:") or which.startswith("stov:"):
    from sentence_transformers import SentenceTransformer
    import torch
    torch.set_num_threads(4)
    kind, name = which.split(":", 1)
    kw = {}
    if kind == "stonnx": kw["backend"] = "onnx"
    if kind == "stov": kw["backend"] = "openvino"
    t0 = time.perf_counter()
    m = SentenceTransformer(name, device="cpu", trust_remote_code=False, **kw)
    m.max_seq_length = 512
    res["load_s"] = round(time.perf_counter() - t0, 1)
    dt, out = timeit(lambda d: m.encode(d, batch_size=16))
    res["dim"] = int(out.shape[1])
res["docs_per_s"] = round(n / dt, 1)
res["ms_per_doc"] = round(1000 * dt / n, 1)
res["cpu"] = platform.processor()
print(json.dumps(res))
