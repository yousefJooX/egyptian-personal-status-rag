# pipeline

Reusable chunking pipeline. Book-specific facts live in a JSON config, the code is generic.

    python -m pipeline.chunk pipeline/books/personal_status.json   # text -> data/chunks.json
    python -m pipeline.check data/chunks.json                      # validate (expect: no problems found)

Old entry points still work: `cd chunking && python main.py` and `python data/check_chunks.py`.

From code (for example an API): `from pipeline.chunk import load_config, run; chunks = run(cfg, write=False)`.

## New book or law field
1. Copy `books/personal_status.json`, change `source`, `out`, `laws` (page ranges, ids, names), `not_headings`.
2. Change the regexes / words only if the book's format differs (`article_regex`, `section_levels`, `bis_word`, ...).
3. Run chunk, then check, and read the chunks around page breaks (that is where `not_headings` entries come from).

`extract/` (PDF/OCR to text) is not part of this yet, see branch `feat/extraction`.
