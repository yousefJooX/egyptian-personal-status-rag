"""Generic article chunker. Everything specific to a book lives in a JSON config (pipeline/books/*.json).

Use from code (e.g. an API endpoint):
    from pipeline.chunk import load_config, run
    chunks = run(load_config("pipeline/books/personal_status.json"), write=False)

Use from the command line:
    python -m pipeline.chunk pipeline/books/personal_status.json

Stages: load_config -> build_chunks (parse text) -> finalize (final fields) -> write_chunks.
Each stage is a plain function that takes and returns data, with no globals and no printing.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent      # repo root; relative paths in a config start here


def load_config(path):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("source", "out", "page_marker", "article_regex", "laws"):
        if key not in cfg:
            raise ValueError(f"config {path}: missing key {key!r}")
    cfg["page_re"] = re.compile(cfg["page_marker"])
    cfg["article_re"] = re.compile(cfg["article_regex"])
    return cfg


def _path(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def law_for_page(cfg, page):
    """(law_id, law_name) for a page number, or (None, None) when the page is not mapped."""
    for law in cfg["laws"]:
        if law["pages"][0] <= page <= law["pages"][1]:
            return law["id"], law["name"]
    return None, None


def article_suffix(cfg, num, extra):
    """'1','' -> a001 | '76','مكرر' -> a076bis | '11','مكرر ثانيا' -> a011bis2"""
    s = f"a{int(num):0{cfg.get('id_digits', 3)}d}"
    if cfg["bis_word"] in extra:
        s += "bis"
        for word, suffix in cfg["ordinal_suffix"].items():
            if word in extra:
                s += suffix
    return s


def is_heading(cfg, line):
    """Short line that is not a sentence -> probably a title."""
    return (0 < len(line.split()) <= cfg["heading_max_words"]
            and line not in cfg["not_headings"]
            and not line.endswith(tuple(cfg["heading_bad_endings"]))
            and not re.search(r"\d", line)
            and not line.startswith(cfg["repealed_word"]))


def update_section(cfg, path, titles):
    """path = [top level, mid level, other title]. Update it with the title lines found before an article.
    A line that starts a top/mid level opens that level; the title lines after it join that level."""
    lv = cfg["section_levels"]
    level = None
    for t in titles:
        if t.startswith(tuple(lv["top"])):
            path[:], level = [t, "", ""], 0
        elif t.startswith(tuple(lv["mid"])):
            path[1:], level = [t, ""], 1
        elif level is None or t.startswith(tuple(lv["sub"])):
            path[2], level = t, 2
        else:
            path[level] += " " + t


def build_chunks(cfg, lines):
    chunks = []    # finished articles
    cur = None     # the article we're filling right now
    page = 0       # current page
    section, section_law = ["", "", ""], None   # titles that apply to the article we're filling

    for raw in lines:
        line = raw.strip()

        # (A) page marker -> remember the page
        m = cfg["page_re"].match(line)
        if m:
            page = int(m.group(1))
            continue

        law_id, law_name = law_for_page(cfg, page)
        m = cfg["article_re"].match(line)

        # (B) a new article starts
        if m and law_id:
            heading = []
            if cur:
                # move titles from the end of the previous article to this one
                # (keep at least one body line: some articles are a single short line)
                while len(cur["lines"]) > 1 and is_heading(cfg, cur["lines"][-1]):
                    heading.insert(0, cur["lines"].pop())
                chunks.append(cur)
            if law_id != section_law:                       # new law -> forget the old titles
                section, section_law = ["", "", ""], law_id
            update_section(cfg, section, heading)
            num, extra = m.group(1), m.group(2).strip()
            label = (num + " " + re.sub(r"\(.*?\)", "", extra)).strip()   # "76 مكرر", drop "(مضافة)"
            suffix = article_suffix(cfg, num, extra)                          # "a076bis"
            cur = {"id": f"{law_id}_{suffix}",
                   "law": law_id, "law_name": law_name,
                   "article": suffix[1:].lstrip("0"),                         # "76bis"
                   "label": label,
                   "heading": " | ".join(heading), "section": [x for x in section if x],
                   "page": page, "lines": []}
            continue

        # (C) a normal line -> add it to the current article
        if cur and line:
            # stop if we left this law's pages or a new law/decree title starts
            if law_id != cur["law"] or line.startswith(tuple(cfg["new_law_prefixes"])):
                chunks.append(cur)
                cur = None
                continue
            cur["lines"].append(line)

    if cur:
        chunks.append(cur)
    return chunks


def finalize(cfg, chunks):
    # text = section title (if any) + "مادة N" line + article body  (Task 1 spec)
    out = []
    for c in chunks:
        body = "\n".join(c["lines"])
        title = "\n".join(c["section"])            # every article keeps its باب/فصل/title, not only the first one
        text = (title + "\n" if title else "") + f"{cfg['article_label']} {c['label']}\n" + body
        out.append({"id": c["id"], "text": text, "law": c["law"], "article": c["article"],
                    "page": c["page"], "law_name": c["law_name"], "heading": c["heading"],
                    "section": " > ".join(c["section"]),
                    "repealed": body.lstrip().startswith(cfg["repealed_word"]),     # "ألغيت بالقانون ..." -> not in force
                    "n_words": len(body.split())})
    return out


def write_chunks(cfg, chunks, out=None):
    out = _path(out or cfg["out"])
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(chunks, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def run(cfg, write=True, out=None):
    """Whole pipeline for one book. Returns the chunks; writes the file unless write=False."""
    with open(_path(cfg["source"]), encoding="utf-8") as f:
        chunks = finalize(cfg, build_chunks(cfg, f))
    if write:
        write_chunks(cfg, chunks, out)
    return chunks


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        sys.exit("usage: python -m pipeline.chunk <config.json>")
    cfg = load_config(argv[0])
    chunks = run(cfg)
    ids = [c["id"] for c in chunks]
    dups = sorted({i for i in ids if ids.count(i) > 1})
    words = sorted(c["n_words"] for c in chunks)
    print("duplicate ids:", dups or "none")
    print("words  min:", words[0], " median:", words[len(words) // 2], " max:", words[-1])
    print(len(chunks), "chunks saved ->", cfg["out"])


if __name__ == "__main__":
    main()
