#!/bin/bash
S="~/AppData/Local/Temp/claude/<id>/b10670c3-58fc-4e7c-ba09-f125f51742b9/scratchpad"
PY="$S/venv_dir/v314/Scripts/python.exe"
export HF_HOME="$S/hf_home"
export HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false
OUT="$S/results.jsonl"
: > "$OUT"
run() { echo ">>> $*" >> "$S/run.log"; timeout 900 "$PY" -I "$S/$1" "${@:2}" >> "$OUT" 2>> "$S/run.log" || echo "{\"failed\": \"$*\"}" >> "$OUT"; }

# static / ONNX / torch embedders
run bench_embed.py m2v:minishlab/potion-base-8M 256
run bench_embed.py m2v:minishlab/potion-retrieval-32M 256
run bench_embed.py m2v:minishlab/potion-multilingual-128M 256
run bench_embed.py fe:sentence-transformers/all-MiniLM-L6-v2 128
run bench_embed.py fe:BAAI/bge-small-en-v1.5 128
run bench_embed.py fe:snowflake/snowflake-arctic-embed-s 128
run bench_embed.py fe:nomic-ai/nomic-embed-text-v1.5-Q 64
run bench_embed.py fe:BAAI/bge-base-en-v1.5 64
run bench_embed.py st:ibm-granite/granite-embedding-small-english-r2 64
run bench_embed.py stonnx:ibm-granite/granite-embedding-small-english-r2 64
run bench_embed.py st:ibm-granite/granite-embedding-97m-multilingual-r2 64
run bench_embed.py stonnx:ibm-granite/granite-embedding-97m-multilingual-r2 64
run bench_embed.py stov:ibm-granite/granite-embedding-97m-multilingual-r2 64
run bench_embed.py st:ibm-granite/granite-embedding-english-r2 32
run bench_embed.py st:Alibaba-NLP/gte-modernbert-base 32
run bench_embed.py st:Qwen/Qwen3-Embedding-0.6B 16

# rerankers (50 candidates)
run bench_rerank.py fe:Xenova/ms-marco-MiniLM-L-6-v2 50
run bench_rerank.py fe:Xenova/ms-marco-MiniLM-L-12-v2 50
run bench_rerank.py fe:jinaai/jina-reranker-v1-tiny-en 50
run bench_rerank.py ce:cross-encoder/ms-marco-MiniLM-L6-v2 50
run bench_rerank.py ce:Alibaba-NLP/gte-reranker-modernbert-base 50
run bench_rerank.py ce:ibm-granite/granite-embedding-reranker-english-r2 50
run bench_rerank.py fe:BAAI/bge-reranker-base 50
echo ALL_EMBED_DONE >> "$S/run.log"

# llama.cpp (prompt 800 tokens, gen 128, 4 threads)
LB="$S/llama_bin/llama-bench.exe"
for m in Qwen3.5-2B-Q4_K_M Qwen3.5-4B-Q4_K_M gemma-4-E4B-it-Q4_K_M; do
  echo ">>> llama-bench $m" >> "$S/run.log"
  timeout 1500 "$LB" -m "$S/ggufs/$m.gguf" -p 800 -n 64 -t 4 -r 2 -o json > "$S/llama_$m.json" 2>> "$S/run.log"
done
echo ALL_DONE >> "$S/run.log"
