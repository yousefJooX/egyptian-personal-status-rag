# Egyptian personal status retrieval benchmark · v1.2

## Intended use
Compare retrieval and answer behavior during development on a fixed Arabic legal corpus. This is a research set with historical and OCR-derived material. It cannot establish current law or legal advice quality.

## Contents
160 prompts, 145 answerable and 15 refusals. The set has 68 literal, 59 paraphrased, 18 multi-article and 15 outside-scope items. Gold IDs cover 126 of 185 records eligible under the repository's repealed flag. Coverage counts records, not legal completeness. Four flagged records remain in the original 189-item corpus. The separate 12 challenge prompts are excluded.

## Sources and collection
The inherited 100 questions are unchanged. Task 8 added 60 targeting uncovered statutes and decrees, eight long-article probes and three tiny-article probes among them. The NCW guide informed topic selection for part of the extension. There is no complete per-question NCW page provenance. Reference text is grounded in [local articles](../../data/chunks.json). See the [team specification](../tasks/Task8-Test-Set-Extension.md). Gold labels can miss alternate evidence. Existing legacy warnings remain.

## Sidecars
- [Question metadata](question_metadata.json) joins by qid. Topic, register and estimated difficulty are proposed annotations pending review. Each source records its law and article as strings to preserve bis variants.
- [Evidence](gold_evidence.json) contains eight verbatim strings, offsets and source hashes. Only q_101–q_108 have paragraph spans. Scoring still uses parent IDs. Finding a parent does not prove the retrieved passage contained the answer.
- [Review log](review_status.csv) records human decisions. Pending never means accepted. q_101 has a duplicated OCR token requiring a scan check.
- [Version history](version.json) records source snapshots. JSON fingerprints use SHA-256 of Python json.dumps(value, sort_keys=True) with default separators, ASCII escaping and UTF-8. Article hashes use the exact UTF-8 text. For edits, update the affected annotations, invalidate old decisions, record a new snapshot and verify all hashes.

## Limits
Questions were selected for diagnostic coverage. Small slices are not population estimates. Do not report development scores as unseen performance. Check source permissions before redistribution. Do not enter identifiable client data in notes.
