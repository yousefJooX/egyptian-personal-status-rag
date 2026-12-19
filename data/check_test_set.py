"""Checks demo/data/test_set.json against data/chunks.json and shows what is not covered yet.

    python data/check_test_set.py           # check + coverage summary
    python data/check_test_set.py --todo    # also write demo/data/coverage_todo.csv (chunks no question uses)
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data" / "chunks.json"
TESTSET = ROOT / "demo" / "data" / "test_set.json"
TODO = ROOT / "demo" / "data" / "coverage_todo.csv"
TYPES = {"literal", "paraphrase", "multi", "off_topic"}
FIELDS = ["qid", "question", "gold_chunks", "answerable", "reference_answer", "type"]
MAX_PER_CHUNK = 3        # more questions than this on one chunk = warning
LEGACY_LAST = 100        # q_001..q_100 were written before the "(مادة N)" rule was checked: warning only
LONG, TINY = 200, 12     # words


def cited(text):
    """'(مادة 41 و42)' -> {'41', '42'}"""
    return {n for grp in re.findall(r"مادة([^)]*)", text) for n in re.findall(r"\d+", grp)}


def main():
    chunks = json.loads(CHUNKS.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in chunks}
    pos = {c["id"]: i for i, c in enumerate(chunks)}
    ts = json.loads(TESTSET.read_text(encoding="utf-8"))
    errors, warnings, no_cite = [], [], []

    for key in ("qid", "question"):
        for v, n in Counter(q.get(key) for q in ts).items():
            if n > 1:
                errors.append(f"duplicate {key}: {v}")

    for q in ts:
        qid = q.get("qid", "?")
        missing = [f for f in FIELDS if f not in q]
        if missing:
            errors.append(f"{qid}: missing fields {missing}")
            continue
        gold = q["gold_chunks"]
        if q["type"] not in TYPES:
            errors.append(f"{qid}: type {q['type']!r} not in {sorted(TYPES)}")
        if q["answerable"] != bool(gold):
            errors.append(f"{qid}: answerable={q['answerable']} but {len(gold)} gold chunks")
        if (q["type"] == "off_topic") == q["answerable"]:
            errors.append(f"{qid}: type {q['type']} does not match answerable={q['answerable']}")
        if q["type"] == "multi" and len(gold) < 2:
            errors.append(f"{qid}: type multi needs 2 or more gold chunks")
        if q["type"] in ("literal", "paraphrase") and len(gold) != 1:
            errors.append(f"{qid}: type {q['type']} needs exactly 1 gold chunk (use multi otherwise)")
        for g in gold:
            if g not in by_id:
                errors.append(f"{qid}: gold id {g} is not in chunks.json")
            elif by_id[g]["repealed"]:
                errors.append(f"{qid}: gold chunk {g} is a repealed article")
        if q["answerable"] and all(g in by_id for g in gold):
            nums = {re.match(r"\d+", by_id[g]["article"]).group() for g in gold}
            c = cited(q["reference_answer"])
            legacy = qid.startswith("q_") and qid[2:].isdigit() and int(qid[2:]) <= LEGACY_LAST
            if not c:
                if legacy:
                    no_cite.append(qid)
                else:
                    errors.append(f"{qid}: reference answer has no '(مادة N)'")
            elif not c & nums:
                errors.append(f"{qid}: reference answer cites {sorted(c)} but gold articles are {sorted(nums)}")
            elif q["type"] == "multi" and not nums <= c:
                warnings.append(f"{qid}: multi, but the answer does not cite all gold articles {sorted(nums - c)}")
        if re.search(r"مادة\s*\(?\s*\d", q["question"]):
            warnings.append(f"{qid}: the question contains an article number (too easy for BM25)")

    if no_cite:
        warnings.append(f"{len(no_cite)} old questions ({no_cite[0]} to {no_cite[-1]}) have no '(مادة N)' in the reference answer")
    used = Counter(g for q in ts for g in q.get("gold_chunks", []))
    for g, n in used.items():
        if n > MAX_PER_CHUNK:
            warnings.append(f"{g}: used by {n} questions (more than {MAX_PER_CHUNK})")

    # ---- summary
    live = [c for c in chunks if not c["repealed"]]
    todo = [c for c in live if c["id"] not in used]
    multi = [q for q in ts if q.get("type") == "multi"]
    adjacent = sum(1 for q in multi if all(pos.get(b, -9) - pos.get(a, 9) == 1
                   for a, b in zip(q["gold_chunks"], q["gold_chunks"][1:])))
    print(f"{len(ts)} questions | {sum(q['answerable'] for q in ts)} answerable | types {dict(Counter(q['type'] for q in ts))}")
    print(f"multi-chunk: {len(multi)} (adjacent articles: {adjacent}, not adjacent: {len(multi) - adjacent})")
    print(f"chunks covered: {len(live) - len(todo)}/{len(live)} | not covered, by law: {dict(Counter(c['law'] for c in todo))}")
    print("long chunks (>%d words) not covered:" % LONG, [c["id"] for c in todo if c["n_words"] > LONG])
    print("tiny chunks (<%d words) not covered:" % TINY, [c["id"] for c in todo if c["n_words"] < TINY])
    for w in warnings:
        print("warning:", w)
    for e in errors:
        print("ERROR:", e)
    print("no errors" if not errors else f"{len(errors)} errors")

    if "--todo" in sys.argv:
        def kind(c):
            return "long" if c["n_words"] > LONG else "tiny" if c["n_words"] < TINY else "normal"

        def preview(c):
            lines = c["text"].split("\n")
            i = next((k for k, l in enumerate(lines) if l.startswith("مادة")), 0)
            return " ".join(lines[i + 1:]).strip()[:100]
        order = {"long": 0, "tiny": 1, "normal": 2}
        rows = sorted(todo, key=lambda c: (order[kind(c)], pos[c["id"]]))
        with open(TODO, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "law", "article", "n_words", "kind", "section", "preview"])
            for c in rows:
                w.writerow([c["id"], c["law"], c["article"], c["n_words"], kind(c), c["section"], preview(c)])
        print(f"wrote {TODO.relative_to(ROOT)} ({len(rows)} chunks)")
    sys.exit(1 if errors else 0)


main()
