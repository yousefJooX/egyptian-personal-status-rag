# Task 8 retrieval lab

**[ابدأ هنا بالمصري — تجربة عملية للتيم](TEAM_GUIDE_AR.md)** · [English documentation](#task-8-retrieval-lab)

**[تشغيل الداشبورد للفريق · Windows / Linux / macOS](START_HERE.md)** · [Dataset review and version history](../dataset_quality/README.md)

Compare five BM25 indexing strategies on the same 160 questions. See [measured results](BASELINE.md). This branch revises wording and labels in the extension only. Re-run every system against this revision. Never compare scores from different input digests as evidence for a better splitter.

## Run from the repository root

Use a clean Python 3.12 virtual environment. The default experiment requires no model downloads, API keys or GPU after installation.

```sh
python -m pip install -r demo/benchmark/requirements.txt
python data/check_test_set.py
python -m unittest discover -s demo/benchmark -v
python demo/benchmark/benchmark.py --output comparison.md
python -m streamlit run demo/benchmark/dashboard.py
```

Open the local address printed by Streamlit. Compare slices, inspect missed evidence and export review tables. Answer and cost uploads use the existing run.py format. Only load files from the exact same test revision. The dashboard checks IDs and cannot prove question text identity from IDs. Full-text factual support and hallucinations require a reviewer.

## Protocol

- Legacy puts all 189 articles in the index for continuity. All five comparison arms exclude the four flagged records. No edits to the production retriever, cache or other team tasks.
- Article indexes one source per record. Fixed uses 80 whitespace words. Sliding uses 80 with 20 overlap. Hierarchical pools article and fixed child hits in one ranking, taking each parent's highest score. It is not a two-stage search.
- LSA fits TF-IDF and a 48-component latent semantic model on eligible articles only, seed 42. Split on sentence or line boundaries below cosine 0.5 or at 80 words. Results can vary across numerical libraries. To additionally try a local SentenceTransformer install sentence-transformers and pass --semantic-model PATH --output experiment.md. That optional neural arm is outside the committed measurements.
- Each method uses the team's Arabic normalization and BM25, an in-memory index and stable source order for ties. Rank all hits then collapse to the first five distinct parent IDs. The evaluation measures article retrieval, not whether a child alone contains the answer. The dashboard displays parent text.
- Binary relevance. Macro averages on 145 answerable items only. Recall divides hits by gold count, precision by five. MRR uses the first relevant reciprocal rank. AP sums precision at relevant ranks divided by min(5, gold count). MAP averages AP. nDCG uses log2(rank+1) discount. Hit and Full mean any and all gold returned. Search times exclude build and generation. The small targeted slices are diagnostic.
- The 15 unanswerable prompts contribute only to refusal scoring with supplied answers. Citation accuracy requires nonempty citations contained in gold among answerable non-refusals. Citation correctness alone does not establish faithfulness.
- Difficulty groups are proxies based on evidence count, source diversity and wording, not calibrated difficulty. The 12 separate challenge rows contain ID, category, prompt, expected behavior, evidence ID if applicable and human rubric. They do not affect benchmark results.

## Review and maintenance

Check q_101 through q_160 against actual evidence in the Inspect tab and verify the five refusals by searching the corpus. Original OCR and older laws require human review. Legacy warnings are preserved. A second team member must review before merging. The coverage checker and Task 8 spec originate from team commit 7316477.

CI checks input integrity, coverage, metrics, reference suffixes including repeated article variants, BM25 regression and dashboard controls. To change the benchmark intentionally, document the revision, refresh coverage with --todo, regenerate BASELINE.md and review the diff before approval. The stored digest covers questions and corpus. LSA is smoke-tested without requiring identical floating point rankings.
