# 08 - Small NLI (contradiction-detection) models for a CPU-only default

Date of research: 2026-11-15. Web research only; nothing was installed, downloaded or run. All CPU latency figures for NLI models below are **estimates** scaled from the measurements in research 03, section 5.2; no source reports a CPU latency for any of these NLI models.

## 0. How to read this report

| Tag | Meaning |
|---|---|
| **[P]** | Read on the primary page (Hugging Face model or dataset card, repository, paper) during this research. Accuracy numbers are still publisher-reported. |
| **[S]** | Secondary source (search summary, third-party page). |
| **[E]** | My estimate or scaling, stated with its basis. |
| **[U]** | Could not verify. Listed again in section 7. |

The question: which small NLI model (entailment / neutral / contradiction) should be the CPU-only default for scoring up to 20 passage pairs per query, given permissive weights and a recorded training-data licence?

---

## 1. Findings (conclusion first)

1. **Default for CPU: `cross-encoder/nli-deberta-v3-xsmall`.** Apache-2.0 weights [P], three-way output, MNLI-mismatched 87.77 and SNLI-test 91.64 [P], ~22M-parameter backbone (70.8M total because of the 128k-token embedding table) [P for 70.8M; E for backbone split], and an ONNX folder that includes an 87.4 MB int8 build [P]. It is the cheapest widely used three-way model with real published accuracy. https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall , https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall/tree/main/onnx
2. **No three-way NLI model passes the strict setting.** None of the sentence-transformers cross-encoders, the EttinX models, the FineCat models, or the large MoritzLaurer models has a publisher statement that the training data is commercially usable, and several include ANLI (CC BY-NC 4.0) [P]. The only family with such a statement is the MoritzLaurer `-c` zero-shot models (MIT), and those are **two-way** (entailment / not_entailment) and base-size or larger, so they are too slow for the reference CPU and cannot separate neutral from contradiction [P]. Plain answer: under the strict setting the right outcome today is the `free` detection level, or the `-c` model on a GPU as a pre-filter only.
3. **Training data of the default is not NC, but it is share-alike.** SNLI is CC BY-SA 4.0 [P]; MultiNLI is mostly OANC-licensed with some CC BY-SA 3.0 and permissive fiction [P]. Whether share-alike reaches model weights is a legal question I did not resolve. The publisher documents nothing about commercial use of the data, so the default fails the strict setting.
4. **Base-model licences add nothing.** DeBERTa-v3 is MIT [P] https://huggingface.co/microsoft/deberta-v3-base ; ModernBERT is Apache-2.0 [P] https://huggingface.co/answerdotai/ModernBERT-base ; Ettin encoders are MIT [P] https://huggingface.co/jhu-clsp/ettin-encoder-68m (individual pre-training dataset licences not stated [P]).
5. **Three-way NLI suits contradiction detection better than two-way fact-checking models.** MiniCheck drops the contradiction class and maps contradiction and neutral to "unsupported" [P, paper]. The one study of conflicts between evidence passages found NLI models have high precision, factual-consistency models (AlignScore, MiniCheck) are weaker on close conflicts, and concluded that strong factual-consistency scorers do not necessarily detect inter-evidence conflicts well [P, abstract and tables]. https://arxiv.org/abs/2410.04068 , https://arxiv.org/html/2410.04068
6. **Long inputs are a real problem.** Two 300-400 token chunks make a 600-800 token pair, beyond the 512 limit that MoritzLaurer states for his models [P]. NLI models trained on sentence pairs lose accuracy on long contexts (NLI-xlarge lost about 18 F1 points on long inputs in the conflict study [P]). Use sentence-level pairs (spec 08 already does: `sentence_pairs_per_pair`) or an AlignScore-style approach of ~350-token chunks with max aggregation [P].

---

## 2. Candidates

Sizes are the Hugging Face parameter counts [P]. "ONNX" says what the model repo shows. "Weights rule" = permissive weights licence. "Strict" = publisher documents commercially usable training data. "Accuracy" says which benchmark; MNLI-mm = MNLI mismatched.

### 2.1 Comparison table

| Model (publisher) | Weights licence | Training data (see 3 for dataset licences) | Params / file | Input | ONNX | Accuracy (publisher) | CPU speed | Weights rule | Strict |
|---|---|---|---|---|---|---|---|---|---|
| **cross-encoder/nli-deberta-v3-xsmall** (sentence-transformers) | Apache-2.0 [P] | SNLI, MNLI [P] | 70.8M; safetensors 283 MB [P] | 512 assumed [U on card] | Yes: fp32 284 MB, O1-O4, int8 87.4 MB (avx2, avx512, vnni, arm64) [P] | SNLI test 91.64; MNLI-mm 87.77 [P] | none reported [P]; est. in 4 | Pass | **Fail** (no statement; CC BY-SA data) |
| cross-encoder/nli-deberta-v3-small | Apache-2.0 [P] | SNLI, MNLI [P] | ~0.1B [P] | 512 assumed [U] | Yes, int8 173 MB [P] | SNLI 91.65; MNLI-mm 87.55 [P] | none; est. ~2-3x xsmall [E] | Pass | Fail |
| cross-encoder/nli-deberta-v3-base | Apache-2.0 [P] | SNLI, MNLI [P] | ~0.2B [P] | 512 assumed [U] | ONNX tag; files not checked [U] | SNLI 92.38; MNLI-mm 90.04 [P] | none; est. 8-14 s for 40 sentence pairs [E] | Pass | Fail |
| cross-encoder/nli-MiniLM2-L6-H768 | Apache-2.0 [P] | SNLI, MNLI [P] | 82.1M [P] | 512 [U] | Yes, int8 82.8 MB [P] | MNLI-mm 86.89 (SBERT table) [P] | none | Pass | Fail |
| cross-encoder/nli-distilroberta-base | Apache-2.0 [P] | SNLI, MNLI [P] | 82.1M [P] | 512 [U] | ONNX tag [P] | MNLI-mm 83.98 (SBERT table) [P] | none | Pass | Fail |
| MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli | MIT [P] | MNLI, FEVER-NLI, ANLI; 763,913 pairs [P] | ~0.2B [P] | 512 [U] | not mentioned [P] | MNLI-m/mm 90.3; ANLI-all 57.9 [P] | none | Pass (weights) | **Fail** (ANLI is NC) |
| MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli | MIT [P] | MNLI, FEVER-NLI, ANLI, LingNLI, WANLI; 885,242 pairs [P] | 0.4B [P] | 512 [U] | no [P] | MNLI-m 91.2 / mm 90.8; ANLI-all 70.2 [P] | none; far too slow on CPU [E] | Pass (weights) | **Fail** (ANLI NC) |
| MoritzLaurer/DeBERTa-v3-xsmall-mnli-fever-anli-ling-binary | MIT [P] | MNLI, FEVER-NLI, LingNLI, ANLI; 782,357 pairs; **binary** [P] | 70.8M [P] | not stated [P] | ONNX tag only [P] | binary: MNLI-m 92.5; ANLI-all 67.6 [P] | none | Pass (weights) | Fail (ANLI) |
| MoritzLaurer/deberta-v3-base-zeroshot-v2.0 | MIT [P] | "broader mix incl. ANLI, WANLI, LingNLI"; card says includes non-commercial data [P] | ~0.2B [P] | 512 [P] | not detailed [P] | zero-shot avg F1 0.643 over 28 tasks [P] | none | Pass (weights) | Fail |
| **MoritzLaurer/deberta-v3-base-zeroshot-v2.0-c** | MIT [P] | Mixtral-8x7B-Instruct synthetic data (dataset Apache-2.0 [P]) + MNLI + FEVER-NLI; publisher says "guaranteed ... only commercially-friendly data" [P] | ~0.2B, F16 [P] | 512 [P] | not mentioned [P] | zero-shot avg F1 0.619 over 28 tasks (no NLI-benchmark numbers) [P] | none; est. 8-14 s for 40 sentence pairs [E] | Pass | **Pass on publisher statement; two-way; flagged** |
| MoritzLaurer/deberta-v3-large-zeroshot-v2.0-c | MIT [P] | same as above [P] | 0.4B [P] | 512 [U] | no [U] | avg F1 0.676 [P] | none | Pass | Pass on publisher statement; two-way; GPU only |
| MoritzLaurer/ModernBERT-base-zeroshot-v2.0 | Apache-2.0 [P] | "same dataset mix as zeroshot-v2.0" (i.e. includes NC data) [P] | ~0.1B [P] | not stated; newer version promised for 8k [P] | Yes (tag) [P] | avg F1 0.813 macro; "slightly worse than DeBERTa-v3" [P] | none | Pass | Fail |
| tasksource/ModernBERT-base-nli | Apache-2.0 [P] | tasksource NLI mix: MNLI, ANLI, SICK, WANLI, doc-nli, LingNLI, FOLIO, FOL-NLI, LogicNLI, Label-NLI [P] | 0.1B (149M) [P] | 8192 native base [P]; not stated for this model | not mentioned [P] | MNLI 0.87; SNLI 0.83; ANLI a1/a2/a3 0.66/0.49/0.44; WANLI 0.74 [P] | none | Pass | Fail (ANLI) |
| dleemiller/finecat-nli-v2-s (68.4M, Ettin-68m) | Apache-2.0 [P] | FineCat-NLI-Reason (ANLI, SNLI, MNLI, NLI-FEVER, LingNLI, WANLI; **dataset tagged CC BY-NC 4.0**) [P] | 68.4M [P] | 8k [P] | not mentioned [P] | MNLI m/mm 86.7/86.6; SNLI 90.8; ANLI r1/r2/r3 66.1/50.0/46.8 [P] | author: ~5,600 pairs/s on an unstated (GPU-class) setup [P, hardware not stated] | Pass (weights) | **Fail** (NC dataset) |
| dleemiller/finecat-nli-v2-m (~150M, Ettin-150m) | Apache-2.0 [P] | same as above, 2.05M pairs, logit distillation from a 27B Qwen3 NLI fine-tune [P] | ~150M [P] | 8k [P] | not mentioned [P] | MNLI m/mm 89.5/89.5; SNLI 92.2; ANLI r1/r2/r3 70.5/51.9/49.8 [P] | ~2,800 pairs/s, hardware not stated [P] | Pass (weights) | **Fail** |
| dleemiller/EttinX-nli-s (68M) | MIT [P] | all-nli-distill = SNLI + MNLI with teacher logits from dleemiller/ModernCE-large-nli [P] | 68.4M [P] | 8192 [P] | not mentioned [P] | MNLI-mm 87.98; SNLI 88.67 or 89.67 (card inconsistent); ANLI r1 33.6 [P] | none ("suited to CPU", unmeasured) [P] | Pass | Fail |
| dleemiller/EttinX-nli-xs (32M) / -xxs (17M) | MIT [S via search listing; xs/xxs pages not opened] | same | 32M / 17M [S] | 8192 [S] | not mentioned [U] | MNLI-mm 83.80 / 80.47 [S] https://cloudfare-proxy.pages.dev/dleemiller/EttinX-nli-s | none | Pass | Fail |
| dleemiller/ModernCE-large-nli | MIT [P] | SNLI, MNLI; initialised from tasksource/ModernBERT-large-nli, whose mix includes ANLI [P] | 395M [P] | 8k assumed [U] | not mentioned | MNLI-mm 92.05; SNLI 92.73 (card also says 91.10) [P] | none | Pass | Fail (lineage) |
| facebook/bart-large-mnli | MIT [P] | MNLI [P] | ~0.4B [P] | not stated [P] | not mentioned [P] | no figure on card [P] | none; too slow [E] | Pass | Fail (no statement) |
| FacebookAI/roberta-large-mnli | MIT [P] | MNLI [P] | ~0.4B [P] | 512 [U] | not mentioned [P] | MNLI dev 90.2 [P] | none | Pass | Fail |
| lytang/MiniCheck-RoBERTa-Large | MIT [P] | 14K synthetic examples generated by **GPT-4** (OpenAI terms apply [U]); initialised from AlignScore-large [P] | 355M [P, paper] | not stated | not mentioned | LLM-AggreFact bal. acc. 72.7 [P, paper]; **two-way** | none | Pass (weights) | Fail |
| lytang/MiniCheck-DeBERTa-v3-Large | MIT [P] | ~35K: 21K ANLI + 14K GPT-4 synthetic [P] | 355M [P] | not stated | no | 72.6 [P, paper] | none | Pass (weights) | **Fail** (ANLI) |
| lytang/MiniCheck-Flan-T5-Large | MIT [P] | ~35K: 21K ANLI + 14K synthetic [P] | 770M [P, paper] | not stated | no | 74.7 [P, paper] | none | Pass (weights) | **Fail** (ANLI) |
| yzha/AlignScore base / large | MIT [P] (metadata only) | 4.7M examples over 7 task types; datasets not listed on the card [P] | 125M / 355M [P] | ~350-token chunks by design [P] | no [U] | LLM-AggreFact 70.4 (large) [P, paper] | none | Pass (weights) | Fail (data not documented) |
| vectara/hallucination_evaluation_model (HHEM-2.1-open) | Apache-2.0 [P] | not stated [P]; base flan-t5-base | ~0.1B [P] | "unlimited" per card [P] | not mentioned; `trust_remote_code` required [P] | bal. acc.: AggreFact-SOTA 76.55, RAGTruth-Summ 64.42, RAGTruth-QA 74.28 [P] | author: under 600 MB RAM and ~1.5 s for a 2k-token input on a modern x86 CPU [P] | Pass | Fail (no data statement); two-way |
| MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7 (multilingual) | MIT [P] | machine-translated MNLI, FEVER-NLI, ANLI, LingNLI, WANLI + XNLI dev; licences not stated [P] | ~0.3B [P] | not stated | no | XNLI-en 87.1; MNLI-m 85.7; ANLI 53.7 [P] | none; slow | Pass (weights) | Fail (ANLI) |

Not found: a ModernBERT- or DeBERTa-based NLI model with an explicit "all training data commercially usable" statement other than the MoritzLaurer `-c` family. A search that finds nothing is not evidence none exists.

### 2.2 Reading the table

- The sentence-transformers cross-encoders are the only family with published ONNX including int8 builds [P].
- FineCat v2 models are the most accurate small models on ANLI and handle 8k inputs, but their training dataset is tagged CC BY-NC 4.0 by its own author and contains ANLI [P]. They carry exactly the trap in the brief.
- EttinX models train on SNLI + MNLI only, but via distillation from a teacher that descends from a model trained on ANLI and others [P]. Whether a distilled student inherits a data restriction is unresolved. Their cards are incomplete (blank weights-source field, wrong citation URL) [P], and their ANLI scores are low (r1 33.6) [P].
- FineCat and EttinX MNLI numbers come from different evaluation protocols than the SBERT table; do not rank across them within about 2 points.

---

## 3. Training-dataset licences (checked at the dataset's own page)

| Dataset | Licence as stated | Source | Effect |
|---|---|---|---|
| SNLI | CC BY-SA 4.0; Flickr30k source also share-alike | https://huggingface.co/datasets/stanfordnlp/snli [P] | Commercial use allowed; **share-alike** |
| MultiNLI | "Majority ... under the OANC's licence"; fiction section "several permissive licences"; hub metadata lists cc-by-3.0, cc-by-sa-3.0, mit, other (OANC) | https://huggingface.co/datasets/nyu-mll/multi_nli [P]; project page defers to the data paper [P] https://cims.nyu.edu/~sbowman/multinli/ | Mixed, mostly permissive; one fiction work CC BY-SA 3.0 [S via search summary] |
| ANLI | CC BY-NC 4.0 | https://huggingface.co/datasets/facebook/anli [P] | **Non-commercial** |
| FEVER / FEVER-NLI | Wikipedia article terms, else CC BY-SA 3.0; "You may not use these files except in compliance with the applicable License Terms" (hub metadata also lists gpl-3.0 as a tag) | https://huggingface.co/datasets/fever/fever [P] | **Share-alike**; unusual tag noted |
| WANLI | CC BY-4.0 on the hub; examples generated with GPT-3 Curie then crowd-revised | https://huggingface.co/datasets/alisawuffles/WANLI [P] | Permissive; OpenAI terms on generated text not examined [U] |
| LingNLI | Hub page says "unknown"; source repo has no licence file | https://huggingface.co/datasets/tasksource/lingnli , https://github.com/Alicia-Parrish/ling_in_loop [P] | **Unlicensed / unknown** |
| DocNLI | Repo code BSD-3-Clause; dataset (on Google Drive) has no stated licence; built from FEVER, MNLI, MCTest | https://github.com/salesforce/DocNLI [P] | Unknown |
| VitaminC | Code MIT; data: Wikipedia article terms, else CC BY-SA 3.0 | https://raw.githubusercontent.com/TalSchuster/VitaminC/main/DATA_LICENSE [P] | Share-alike |
| synthetic_zeroshot_mixtral_v0.1 | Apache-2.0 on the hub; terms of the generating model not stated on the page | https://huggingface.co/datasets/MoritzLaurer/synthetic_zeroshot_mixtral_v0.1 [P] | Permissive; Mixtral licence not checked [U] |
| FineCat-NLI | CC BY-NC 4.0 ("subject to the licences of all constituent datasets") | https://huggingface.co/datasets/dleemiller/FineCat-NLI [P] | **Non-commercial** |
| MiniCheck synthetic data | Generated by GPT-4 (and GPT-3.5 for decomposition) | https://arxiv.org/html/2404.10774 [P] | Provider terms apply [U] |

So even the "clean-looking" SNLI+MNLI models carry **share-alike** (not non-commercial) data. Whether that matters for weights is a legal question; record it in the catalog's training-data note and let counsel decide.

---

## 4. CPU speed: what is known and what is estimated

Reported by a source: nothing for any NLI model on CPU. Searches for a published ms-per-pair figure for nli-deberta-v3-xsmall returned none [S, absence of results is not proof]. HHEM's own card reports ~1.5 s for a 2k-token input on a modern x86 CPU [P]. FineCat's pairs/s figures give no hardware [P].

Reference measurements (research 03, section 5.2, ONNX, 4 threads, ~150-token query+passage) [M in that report]: MiniLM-L6-H384 37 ms/pair; MiniLM-L12-H384 (33M) 83 ms/pair; bge-reranker-base (12 layers, hidden 768) 458 ms/pair; 149M ModernBERT cross-encoders 760 ms/pair in torch fp32.

**Estimate for the default (nli-deberta-v3-xsmall) [E].** Its encoder is 12 layers at hidden size 384 (same encoder shape as MiniLM-L12-H384; the 384/12 shape is from my memory of the DeBERTa-v3-xsmall config, not checked here [U]). DeBERTa's disentangled attention costs more than BERT attention; I assume 1.3-2x. So:

| Input | Basis | Per input | 20 pairs |
|---|---|---|---|
| ~150-token pair, fp32 ONNX | 83 ms x 1.3-2 | ~110-170 ms | **~2.2-3.4 s** |
| same, int8 ONNX | 2.7-3.4x faster for CPU int8 (Vespa, in research 03 section 3.3 [V]) | ~35-60 ms | ~0.7-1.2 s [E; assumes the avx512_vnni build runs on the i7-1065G7, not checked] |
| sentence pair, ~60 tokens, 40 inputs (2 per chunk pair, spec 08 default) | linear in tokens | ~45-70 ms fp32 | ~1.8-2.8 s fp32; ~0.7-1.1 s int8 |
| 512-token truncated chunk pair, 20 inputs | ~3.4x the 150-token cost | ~370-580 ms fp32 | ~7-12 s fp32 (too slow) |

Headline: **about 2-3 s for 20 pairs in fp32 ONNX, about 1 s with the int8 build, estimated by scaling, not reported by any source.** This sits inside the 3,000 ms `local_time_budget_ms` default only for sentence-level inputs. nli-deberta-v3-base would be roughly 4-6x slower [E] and is not a CPU default.

---

## 5. Two-way versus three-way

| Evidence | Finding | Source |
|---|---|---|
| MiniCheck | Authors drop the contradiction class, mapping contradiction and neutral to "unsupported" | https://arxiv.org/html/2404.10774 [P] |
| Evidence-conflict study (ECon) | NLI and LLM detectors: high precision, low recall for weaker ones; FC models (AlignScore, MiniCheck) lower precision (e.g. MiniCheck-D short: P 67.2, R 99.0); "strong factual-consistency evaluators do not necessarily detect nuanced inter-evidence conflicts well" | https://arxiv.org/abs/2410.04068 , https://arxiv.org/html/2410.04068 [P] |
| ECon, long inputs | NLI-xlarge F1 falls from 88.4 to 70.2 on long context; NLI-xxlarge holds at 90.9; FC models are more length-robust | https://arxiv.org/html/2410.04068 [P] |
| Two-way output of `-c` models | "entailment" vs "not_entailment" cannot tell contradiction from neutral | https://huggingface.co/MoritzLaurer/deberta-v3-base-zeroshot-v2.0 [P] |

Conclusion: three-way NLI is the better match for "do these two passages contradict". Fact-checking (two-way) models answer "is the claim supported by the document", which is asymmetric and miscasts unrelated pairs as unsupported. Caveat: the ECon models were large (xlarge/xxlarge), so the finding is directional for small models [E]. The `CFL` thresholds (0.80 contradiction, 0.40 uncertain floor) need calibration on a real set [CAL].

---

## 6. Recommendation

| Role | Pick | Why | Cost |
|---|---|---|---|
| **Default, CPU-only** | `cross-encoder/nli-deberta-v3-xsmall`, ONNX int8 (avx512_vnni or avx2 build) | Apache-2.0, three-way, best accuracy per FLOP among clean-weights models, ONNX shipped; run on sentence pairs | ~1-3 s per 20 pairs [E]; 87 MB (int8) |
| **Cheaper fallback** | `dleemiller/EttinX-nli-xxs` (17M) as an opt-in; otherwise drop to detection level `free` | About 4x less compute than the default by my shape estimate [E, Ettin-17m shape from memory, U]; MNLI-mm 80.47 [S]; MIT | No ONNX published; distilled-teacher lineage; incomplete cards. If the project wants a fallback with a published ONNX and int8 build, `nli-MiniLM2-L6-H768` (82.8 MB int8) exists but by shape (6 x 768) it is not cheaper than the default [E] |
| **Stronger, GPU profiles** | `cross-encoder/nli-deberta-v3-base` (Apache-2.0, SNLI+MNLI, MNLI-mm 90.04) | Same licence story as the default, clean lineage | GPU or opt-in slow CPU mode |
| Accuracy-first, flagged | `finecat-nli-v2-m` or `MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli` | Highest ANLI scores (70.5 / 70.2) but NC data in training | Show the training-data note; never default; not under strict |
| **Strict setting** | **No qualifying three-way model.** Only `MoritzLaurer/deberta-v3-base-zeroshot-v2.0-c` (or the large `-c`) meets the publisher-statement test, with caveats | Falls back to `free` with `CFL_NLI_UNAVAILABLE` (spec CFL-212) unless the user opts into the `-c` model as a GPU-side entailment pre-filter | Two-way; FEVER share-alike; Mixtral terms unchecked; too slow for the reference CPU |

Decision for the catalog: record SNLI/MNLI share-alike in the default's training-data note; mark the default `strict: false`, and the `-c` models `strict: publisher-statement` with the caveats above.

Handling long passages: split each chunk into sentences, score sentence pairs, take the maximum contradiction probability (AlignScore's published aggregation is ~350-token chunks with max over claim sentences [P] https://github.com/yuh-zha/AlignScore); truncate to 512 only as a last resort.

---

## 7. What I could not verify

- Any CPU latency for any NLI model (all figures in section 4 are [E]).
- Max input length of the sentence-transformers NLI cross-encoders (cards do not state it; 512 assumed).
- The layer and hidden sizes of DeBERTa-v3-xsmall and Ettin encoders (from memory).
- Whether the avx512_vnni int8 build runs on the i7-1065G7, and its accuracy loss.
- Whether share-alike (SNLI, FEVER, VitaminC) applies to trained weights; legal question.
- Licences of LingNLI and DocNLI (none stated at primary sources); Mixtral's and GPT-4's output terms for the synthetic data.
- Licences and model pages of EttinX-nli-xs/xxs and finecat-nli-v2-xs/xxs (only the search listing and the s/m pages were read).
- ONNX status of nli-deberta-v3-base and of the MoritzLaurer models (tags only).
- HHEM-2.1-open training data (card silent).
- The exact MNLI genre-by-genre licensing (hub card only; the data paper not read).
- AlignScore's dataset list and checkpoint licence beyond the MIT metadata tag.
- No model-card text addressed to AI assistants was found.

---

## 8. Sources

Model cards (primary):
- https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall , .../nli-deberta-v3-small , .../nli-deberta-v3-base , .../nli-MiniLM2-L6-H768 , .../nli-distilroberta-base
- https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall/tree/main/onnx , .../nli-deberta-v3-small/tree/main/onnx , .../nli-MiniLM2-L6-H768/tree/main/onnx
- https://www.sbert.net/docs/cross_encoder/pretrained_models.html
- https://huggingface.co/MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli , .../DeBERTa-v3-large-mnli-fever-anli-ling-wanli , .../DeBERTa-v3-xsmall-mnli-fever-anli-ling-binary , .../deberta-v3-base-zeroshot-v2.0 , .../deberta-v3-base-zeroshot-v2.0-c , .../deberta-v3-large-zeroshot-v2.0-c , .../ModernBERT-base-zeroshot-v2.0 , .../mDeBERTa-v3-base-xnli-multilingual-nli-2mil7
- https://huggingface.co/tasksource/ModernBERT-base-nli
- https://huggingface.co/dleemiller/finecat-nli-v2-m , .../finecat-nli-v2-s , .../EttinX-nli-s , .../ModernCE-large-nli , https://huggingface.co/collections/dleemiller/finecat-nli-v2
- https://huggingface.co/vectara/hallucination_evaluation_model
- https://huggingface.co/lytang/MiniCheck-RoBERTa-Large , .../MiniCheck-Flan-T5-Large , .../MiniCheck-DeBERTa-v3-Large
- https://huggingface.co/yzha/AlignScore , https://github.com/yuh-zha/AlignScore , https://github.com/Liyan06/MiniCheck
- https://huggingface.co/facebook/bart-large-mnli , https://huggingface.co/FacebookAI/roberta-large-mnli
- Base models: https://huggingface.co/microsoft/deberta-v3-base , https://huggingface.co/answerdotai/ModernBERT-base , https://huggingface.co/jhu-clsp/ettin-encoder-68m

Datasets: https://huggingface.co/datasets/stanfordnlp/snli , https://huggingface.co/datasets/nyu-mll/multi_nli , https://cims.nyu.edu/~sbowman/multinli/ , https://huggingface.co/datasets/facebook/anli , https://huggingface.co/datasets/fever/fever , https://huggingface.co/datasets/alisawuffles/WANLI , https://huggingface.co/datasets/tasksource/lingnli , https://github.com/Alicia-Parrish/ling_in_loop , https://github.com/salesforce/DocNLI , https://raw.githubusercontent.com/TalSchuster/VitaminC/main/DATA_LICENSE , https://huggingface.co/datasets/MoritzLaurer/synthetic_zeroshot_mixtral_v0.1 , https://huggingface.co/datasets/dleemiller/FineCat-NLI , https://huggingface.co/datasets/dleemiller/all-nli-distill

Papers: https://arxiv.org/html/2404.10774 (MiniCheck), https://arxiv.org/abs/2410.04068 and https://arxiv.org/html/2410.04068 (evidence conflicts)

Secondary: search listing of EttinX-nli-xs/xxs, https://cloudfare-proxy.pages.dev/dleemiller/EttinX-nli-s (a proxy mirror, not the primary host).

Local: docs/research/03-models.md sections 3.3 and 5.2; docs/specs/08-conflict-resolution.md sections 4.2 and 15; docs/research/02-conflict-resolution-and-attribution.md section 9.
