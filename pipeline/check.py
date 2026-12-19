"""Generic chunk validation. check(chunks) returns a list of problem strings (empty = OK).

    python -m pipeline.check data/chunks.json
"""
import json
import re
import sys
from pathlib import Path

ART_RE = re.compile(r"^(\d+)(bis(\d)?)?$")       # "76", "76bis", "11bis2"


def article_key(article):
    """'76' -> (76, 0) | '76bis' -> (76, 1) | '11bis2' -> (11, 2)"""
    m = ART_RE.match(article)
    if not m:
        return None
    num, bis, level = m.groups()
    return int(num), (int(level) if level else 1) if bis else 0


def check(chunks):
    problems = []

    # 1) ids are unique
    seen = set()
    for c in chunks:
        if c["id"] in seen:
            problems.append(f"duplicate id: {c['id']}")
        seen.add(c["id"])

    # 2) no empty text, article format is valid
    for c in chunks:
        if not c["text"].strip():
            problems.append(f"empty text: {c['id']}")
        if article_key(c["article"]) is None:
            problems.append(f"bad article format: {c['id']} -> {c['article']!r}")

    # 3) article numbers increase inside each law
    last = {}
    for c in chunks:
        key = article_key(c["article"])
        if key is None:
            continue
        prev = last.get(c["law"])
        if prev and key <= prev[0]:
            problems.append(f"order: {c['id']} comes after {prev[1]}")
        last[c["law"]] = (key, c["id"])

    # 4) no gap in the article numbers of a law (a missing article, e.g. 55 was missing once)
    for law in {c["law"] for c in chunks}:
        nums = {article_key(c["article"])[0] for c in chunks if c["law"] == law and article_key(c["article"])}
        problems += [f"gap: {law} has no article {n}" for n in range(1, max(nums) + 1) if n not in nums]

    return problems


def main(path):
    chunks = json.loads(Path(path).read_text(encoding="utf-8"))
    problems = check(chunks)
    print(len(chunks), "chunks checked")
    print("\n".join(problems) if problems else "no problems found")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "data/chunks.json"))
