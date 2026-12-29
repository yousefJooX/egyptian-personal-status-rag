"""Validate the Task 8 sidecars with Python's standard library only."""

import csv
from datetime import date
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(folder=HERE):
    def read(p):
        return json.loads(p.read_text(encoding="utf-8"))

    qs = read(folder.parent / "data/test_set.json")
    corpus = read(folder.parents[1] / "data/chunks.json")
    manifest = read(folder / "version.json")
    meta = read(folder / "question_metadata.json")
    evidence = read(folder / "gold_evidence.json")
    with (folder / "review_status.csv").open(encoding="utf-8-sig", newline="") as f:
        reviews = list(csv.DictReader(f))

    def index(items):
        result = {x["qid"]: x for x in items}
        check(len(items) == len(result), "duplicate ID")
        return result

    qmap = index(qs)
    chunks = {c["id"]: c for c in corpus if not c["repealed"]}
    current = manifest["history"][-1]
    check(
        current["version"] == manifest["current"]
        and len(qs) == current["questions"]
        and current["sha256"] == digest(qs)
        and current["answerable"] == sum(q["answerable"] for q in qs),
        "test set drift",
    )
    check(digest(qs[:100]) == manifest["history"][0]["sha256"], "legacy drift")
    check(
        digest(corpus) == manifest["corpus_sha256"]
        and len(chunks) == manifest["eligible"],
        "source drift",
    )
    check(
        len({g for q in qs for g in q["gold_chunks"]}) == current["covered"],
        "coverage drift",
    )
    check(
        index(meta).keys() == qmap.keys() == index(reviews).keys(),
        "incomplete sidecars",
    )
    for m in meta:
        k = m["qid"]
        check(
            m["sources"]
            == [
                dict(chunk_id=g, law=chunks[g]["law"], article=chunks[g]["article"])
                for g in qmap[k]["gold_chunks"]
            ],
            k + " sources",
        )
    check(digest(meta) == manifest["metadata_sha256"], "metadata changed")
    check(
        set(index(evidence)) == {f"q_{i}" for i in range(101, 109)},
        "long evidence coverage",
    )
    for e in evidence:
        k = e["qid"]
        check(e["chunk_id"] in qmap[k]["gold_chunks"], k + " incorrect parent")
        text = chunks[e["chunk_id"]]["text"]
        a, b = e["start"], e["end"]
        check(
            0 <= a < b <= len(text)
            and text[a:b] == e["text"]
            and hashlib.sha256(text.encode()).hexdigest() == e["source_sha256"],
            k + " evidence drift",
        )
    check(digest(evidence) == manifest["evidence_sha256"], "evidence changed")
    for r in reviews:
        k = r["qid"]
        check(digest(qmap[k]) == r["question_sha256"], k + " stale review")
        check(
            r["status"] in {"pending", "approved", "rejected", "needs_revision"},
            k + " status",
        )
        if r["status"] != "pending":
            check(
                r["reviewer"].strip() and date.fromisoformat(r["review_date"]),
                k + " reviewer or date missing",
            )
            if r["status"] != "approved":
                check(r["notes"].strip(), k + " notes required")
    return manifest, meta, evidence, reviews


if __name__ == "__main__":
    version, metadata, spans, review = validate()
    print(
        f"Dataset {version['current']} verified | {len(metadata)} records | {len(spans)} exact spans | {sum(r['status'] == 'approved' for r in review)} approved"
    )
