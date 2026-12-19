import extract as e

def tsv(lines, h=1000):
    rows = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
            f"1\t1\t0\t0\t0\t0\t0\t0\t800\t{h}\t-1\t"]
    for n, (words, top) in enumerate(lines, 1):
        for k, w in enumerate(words):
            rows.append(f"5\t1\t{n}\t1\t1\t{k+1}\t{700-k*50}\t{top}\t40\t20\t90\t{w}")
    return "\n".join(rows) + "\n"

def test_article_number():
    assert e.article_number("مادة 12") == "12"
    assert e.article_number("مادة 4ه") is None
    assert e.article_number("مادة ه") is None
    assert e.article_number("نص عادي") is None

def test_merge_replaces_garbled_number_and_keeps_words():
    t = tsv([(["مادة", "4ه"], 100), (['نص', '"مقتبس"'], 200)])
    out, uncertain = e.merge_article_numbers("", t, [(0.11, "9")])
    assert out.splitlines()[0] == "مادة 9" and "مقتبس" in out and not uncertain

def test_merge_flags_heading_without_anchor():
    t = tsv([(["مادة", "7"], 100)])
    assert e.merge_article_numbers("", t, [(0.9, "3")])[1] is True

def test_sequence_break_and_restarts():
    pages = {1: ["مادة 1"], 2: ["مادة 2"], 3: ["مادة 11"]}
    assert e.sequence_break_pages(pages) == {3}
    pages = {1: ["مادة 1"], 2: ["مادة 2"], 3: ["مادة 40"], 4: ["مادة 41"]}
    assert e.sequence_break_pages(pages) == {3}
    assert e.sequence_break_pages(pages, restarts={3}) == set()
