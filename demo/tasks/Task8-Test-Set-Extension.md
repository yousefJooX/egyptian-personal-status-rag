# Task 8: Extend the test set (100 -> about 160 questions)

Owner: one team member, plus a second member as reviewer. Branch: `feat/test-set-extension`, from `main`, PR to `main`.

## Why

`data/check_test_set.py` shows what the 100 current questions miss:

- Only 69 of 185 chunks have a question. 116 have none (list in `demo/data/coverage_todo.csv`).
- 4 long chunks have no question: `law1_2000_a009`, `law1_2000_a015`, `decree1089_2000_a009`, `decree1090_2000_a002`. We cannot test chunking changes for long articles without them.
- 3 tiny chunks have none: `law25_1920_a011`, `decree1087_2000_a006`, `decree1088_2000_a010`.
- Decrees are almost untested (decree1088 has 1 question for 23 chunks; decrees 1086, 1089, 1090 have none).
- Only 8 questions need more than one chunk, and 6 of those 8 use neighbouring articles.
- `law25_1929_a020` has 8 questions and `law25_1920_a001` has 5, which skews the recall numbers.

## Source of questions

Use the Q&A section of the NCW book (`raw/secondary/ncw_personal_status_guide_2021.pdf`; if the Q&A is in another file, use that one). Each book question has an answer and the chapter(s) used to answer it.

This changes the old rule in Task 2 ("do not use questions copied from the book's Q&A"). New rule:

- Use the book for **topics** and for **which chapters/articles to look at**. Real user questions are the best style guide.
- **Write the question in your own words.** Do not copy the book's sentence.
- The chapter the book cites is only a hint. **Choose `gold_chunks` by reading the chunk text in `data/chunks.json`**: every chunk needed to answer must be listed, and no chunk that is not needed.
- **Write `reference_answer` from the chunk text**, not from the book's answer (the book adds practical advice and other sources that our chunks do not contain).
- If the book's answer is not in our chunks, either skip the question, or use it as `off_topic` (legal but not covered). For that, search `chunks.json` for the key words first.
- The Q&A text in our extracted `.txt` is garbled. Read the PDF itself.

## What to write (about 60 new questions)

| Target | Questions |
|---|---|
| The 4 uncovered long chunks. Ask about a part in the middle or end of the article, not its first lines | 2 each = 8 |
| The 3 uncovered tiny chunks | 1 each = 3 |
| Decrees 1086, 1088, 1089, 1090 (see `coverage_todo.csv`) | at least 20 in total |
| Multi-chunk (`type: multi`, 2 or 3 gold chunks). At least 5 must use chunks that are NOT neighbouring articles, or come from different laws or decrees (for example a law and its decree) | at least 10 |
| `off_topic`, the harder kind: legal but not in our text | 5 |
| Anything else, with priority to chunks listed in `coverage_todo.csv` | the rest |

Rules for every question:

- At most 3 questions on the same gold chunk (checked by the script).
- About half the questions in Egyptian colloquial Arabic, half in simple formal Arabic.
- Do not write an article number in the question (7 current questions do, which makes them easy for BM25).
- Mix `literal` (uses the article's own words) and `paraphrase` (different words).

## Output

Append to `demo/data/test_set.json`, same format as the existing questions:

```json
{
  "qid": "q_101",
  "question": "...",
  "gold_chunks": ["decree1089_2000_a009"],
  "answerable": true,
  "reference_answer": "... (مادة 9)",
  "type": "paraphrase"
}
```

- New ids start at `q_101`. **Do not edit, delete or renumber q_001 to q_100**: saved results use them.
- `type` is one of `literal`, `paraphrase` (exactly 1 gold chunk), `multi` (2 or more), `off_topic` (empty `gold_chunks`, `answerable: false`, reference answer `لم أجد إجابة في القواعد المتاحة.`).
- Every answerable reference answer is one or two sentences and ends with the article number: `(مادة N)`. For multi-chunk questions cite all of them: `(مادة 43 و44)`.

## Check before the PR

```
python data/check_test_set.py          # must end with: no errors
python data/check_test_set.py --todo   # refreshes demo/data/coverage_todo.csv
```

The script checks: fields, unique ids and questions, `type` matches `gold_chunks`, gold ids exist and are not repealed articles, the reference answer cites a gold article. It also prints coverage.

## Done when

- The script says `no errors`.
- At least 150 questions in total, and chunks covered is higher than 69 of 185 (aim for more than 110).
- All 4 long chunks and all 3 tiny chunks have at least one question.
- A second member has read every new reference answer against its chunk text and agrees.
- The PR description has the "before and after" lines printed by the script (questions, multi-chunk, chunks covered).

## Note

When this merges, recall numbers change because the test set changed. We re-run the retrieval comparison on the new set before comparing any new chunking strategy.

## Known issue (not part of this task)

q_036 to q_100 have no "(مادة N)" in their reference answers. The script only warns about these old questions. They can be backfilled later from `gold_chunks`.
