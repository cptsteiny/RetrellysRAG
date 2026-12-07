# Benchmarks: raw measurements and scripts

Scripts, logs and result files behind the measurements in `docs/research/`. Re-running a
benchmark needs the packages named in the script; no script here is part of the product.

## Test inputs kept outside the repository

Three third-party files were used as benchmark inputs. They are not redistributed here
(they are large, and the first is a copyrighted publication). The owner keeps a copy in an
archive directory beside the repository, not tracked by git. No script in this
directory names them, so no log or script needs them except to re-run a benchmark on the same sample inputs.

| File | What it was | Source |
|---|---|---|
| `fed.txt` | Text of a 2011 monograph, a long-document sample input | Shokouhi and Si, *Federated Search*, Foundations and Trends in Information Retrieval 5(1), 2011, DOI 10.1561/1500000010 |
| `docdoc.py` | Copy of the `docling_core/types/doc/document.py` module, a large source-file sample input | Docling (docling-core), MIT licence, https://github.com/docling-project/docling-core; the copy names no package version, and its schema handling mentions version 1.11.0 |
| `b_base.py` | Copy of the `docling_core/types/base.py` module, a small source-file sample input | Docling (docling-core), MIT licence, same repository and version note as above |

## Logs removed

`bench_us1m.log` (empty) was removed.
