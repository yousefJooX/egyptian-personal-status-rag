# Independent review

1. Use Dataset review in the dashboard. Start with Extension. Select the ID and read the question, reference and all source texts. Check that each listed article is necessary and that no condition or exception is missing. Search for alternative evidence in the corpus. For a refusal search synonyms and alternate spellings across all eligible articles.
2. Check q_101–q_108 against the scan if wording is unclear. Offsets are zero-based Unicode code points in the parsed text, ending just before end. Do not trim or normalize before slicing. For a new splitter, retain parent ID and source offsets. A child contains the complete marked span when parent IDs match, child.start <= span.start and child.end >= span.end. For overlapping children, check whether their union covers the span without gaps.
3. Update only the matching row of review_status.csv. Keep qid and hash unchanged. Use pending, approved, rejected or needs_revision. Any decision requires an independent reviewer ID and ISO date YYYY-MM-DD. Give reasons for rejection or revision. Keep CSV in UTF-8. Downloading the dashboard sheet does not save edits to GitHub.
4. Run python demo/dataset_quality/validate_quality.py. Submit the log for team review. Never approve your own proposed answers. Escalate legal uncertainty to a qualified reviewer.

## Labels
Use formal_ar for predominantly standard Arabic and egyptian_ar for colloquial or mixed Egyptian phrasing. Topic is a short English domain tag. Reasoning priority is scope_check, multi_evidence, conditional, then lookup. Difficulty proxies are refusal for outside scope, hard for multi, medium for paraphrase or conditional, easy otherwise. These are provisional labels, not measured human difficulty.
