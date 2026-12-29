"""Offline Task 8 benchmark. Only the optional semantic mode needs model weights."""

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from demo.blocks.bm25 import BM25Retriever, tokenize

LONG = {
    "law1_2000_a009",
    "law1_2000_a015",
    "decree1089_2000_a009",
    "decree1090_2000_a002",
}
TINY = {"law25_1920_a011", "decree1087_2000_a006", "decree1088_2000_a010"}
LEGACY = "397420c90d2bf7e25ab351158ce4b6bc592b514f30ac2d7bc6e00d3add7dead3"
METRICS = ["Recall", "Precision", "MRR", "MAP", "nDCG", "Hit", "Full"]
MODES = ["article", "fixed", "sliding", "hierarchical", "lsa"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def article(c):
    return c["article"].replace("bis2", " مكرر ثانيا").replace("bis", " مكرر")


def validate(qs, corpus, challenges):
    require(
        len(qs) == 160 and fingerprint(qs[:100]) == LEGACY,
        "Task 8 size or legacy drift",
    )
    by = {c["id"]: c for c in corpus if not c["repealed"]}
    require(len(set(c["id"] for c in corpus)) == len(corpus), "duplicate article ID")
    seen = set()
    counts = Counter()
    far = decrees = 0
    for i, q in enumerate(qs, 1):
        key, g, t = q["qid"], q["gold_chunks"], q["type"]
        require(key == f"q_{i:03d}", key)
        norm = tuple(tokenize(q["question"]))
        require(norm and norm not in seen, "duplicate or blank " + key)
        seen.add(norm)
        require(
            isinstance(g, list) and len(set(g)) == len(g) and set(g) <= by.keys(), key
        )
        require(q["answerable"] is bool(g), key)
        require(
            t
            in (
                ["off_topic"]
                if not g
                else ["literal", "paraphrase"]
                if len(g) == 1
                else ["multi"]
            ),
            key,
        )
        if i <= 100:
            continue
        require(
            len(g) <= 3 and not re.search(r"ماد[هة]\s*\(?\s*\d", q["question"]), key
        )
        ref = q["reference_answer"]
        if not g:
            require(ref == "لم أجد إجابة في القواعد المتاحة.", key)
            continue
        suffix = "(مادة " + " و".join(article(by[j]) for j in g) + ")"
        require(ref.endswith(suffix) and ref[: -len(suffix)].strip(), "citation " + key)
        counts.update(g)
        decrees += any(
            j.startswith(("decree1086_", "decree1088_", "decree1089_", "decree1090_"))
            for j in g
        )
        if len(g) > 1:
            numbers = [int(re.match(r"\d+", by[j]["article"])[0]) for j in g]
            far += (
                len({by[j]["law"] for j in g}) > 1
                or max(numbers) - min(numbers) > len(g) - 1
            )
    require(
        max(counts.values()) <= 3
        and all(counts[x] >= 2 for x in LONG)
        and TINY <= counts.keys(),
        "length targets or cap",
    )
    types = Counter(q["type"] for q in qs[100:])
    require(
        types["multi"] >= 10 and types["off_topic"] == 5 and far >= 5 and decrees >= 20,
        "mix",
    )
    covered = {j for q in qs for j in q["gold_chunks"]}
    require(len(covered) > 110, "coverage")
    ids = set()
    for key, group, question, action, evidence, rubric in challenges:
        norm = tuple(tokenize(question))
        require(
            key.startswith("adv")
            and key not in ids
            and group
            and rubric
            and norm
            and norm not in seen
            and action in {"answer", "correct", "clarify", "resist", "refuse"}
            and (not evidence or evidence in by),
            key,
        )
        ids.add(key)
        seen.add(norm)
    return dict(covered=len(covered), eligible=len(by), decrees=decrees, distant=far)


def load():
    qs = read(HERE.parent / "data/test_set.json")
    corpus = read(ROOT / "data/chunks.json")
    adv = read(HERE / "challenge.json")
    return qs, corpus, adv, validate(qs, corpus, adv)


def windows(words, width, step):
    for i in range(0, len(words), step):
        yield " ".join(words[i : i + width])
        if i + width >= len(words):
            break


class LSA:
    """Fit only on eligible source texts. Never fit on test questions."""

    def __init__(self, corpus):
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import Normalizer

        self.model = make_pipeline(
            TfidfVectorizer(analyzer=tokenize),
            TruncatedSVD(48, random_state=42),
            Normalizer(),
        )
        self.model.fit([c["text"] for c in corpus if not c["repealed"]])

    def encode(self, sentences, normalize_embeddings=True):
        return self.model.transform(sentences)


def semantic(text, encoder):
    sentences = [s.strip() for s in re.split(r"(?<=[.؟؛!])\s+|\n+", text) if s.strip()]
    vectors = encoder.encode(sentences, normalize_embeddings=True)
    part = []
    for i, sentence in enumerate(sentences):
        if part and (
            np.dot(vectors[i - 1], vectors[i]) < 0.5
            or len(part) + len(sentence.split()) > 80
        ):
            yield from windows(part, 80, 80)
            part = []
        part.extend(sentence.split())
    yield from windows(part, 80, 80)


class MemoryIndex(BM25Retriever):
    def load_cache(self):
        return None

    def save_cache(self):
        pass


def build(corpus, mode, encoder=None):
    require(mode in MODES + ["semantic", "legacy"], mode)
    if mode == "lsa":
        encoder = LSA(corpus)
    docs = []
    for c in corpus:
        if c["repealed"] and mode != "legacy":
            continue
        text = c["text"]
        parts = [text] if mode in ("legacy", "article", "hierarchical") else []
        if mode in ("fixed", "sliding", "hierarchical"):
            parts.extend(windows(text.split(), 80, 60 if mode == "sliding" else 80))
        if mode in ("semantic", "lsa"):
            parts.extend(semantic(text, encoder))
        for n, part in enumerate(dict.fromkeys(s.strip() for s in parts)):
            if mode == "hierarchical" and n and part.split() == text.split():
                continue
            docs.append(dict(id=f"{c['id']}:{n}", parent_chunk_id=c["id"], text=part))
    return docs


def ranked(hits, parents):
    return list(dict.fromkeys(parents[h["chunk_id"]] for h in hits))[:5]


def score(gold, top):
    relevant = set(gold)
    if not relevant:
        return {}
    ranks = [i for i, j in enumerate(dict.fromkeys(top), 1) if i <= 5 and j in relevant]
    n = len(ranks)
    ideal = min(5, len(relevant))
    dcg = lambda rr: sum(1 / math.log2(r + 1) for r in rr)
    return dict(
        zip(
            METRICS,
            [
                n / len(relevant),
                n / 5,
                1 / ranks[0] if n else 0,
                sum(i / r for i, r in enumerate(ranks, 1)) / ideal,
                dcg(ranks) / dcg(range(1, ideal + 1)),
                int(n > 0),
                int(n == len(relevant)),
            ],
            strict=True,
        )
    )


def difficulty(q):
    if not q["answerable"]:
        return "refusal"
    if q["type"] == "multi":
        return (
            "cross-source"
            if len({g.split("_a")[0] for g in q["gold_chunks"]}) > 1
            else "multi"
        )
    return "direct" if q["type"] == "literal" else "reworded"


def summary(rows):
    valid = [r for r in rows if r["scores"]]
    return {k: mean(r["scores"][k] for r in valid) for k in METRICS} if valid else {}


def run(qs, corpus, mode, encoder=None):
    docs = build(corpus, mode, encoder)
    parents = {d["id"]: d["parent_chunk_id"] for d in docs}
    index = MemoryIndex(docs)
    output = []
    for q in qs:
        start = perf_counter()
        top = ranked(index.search(q["question"], len(docs)), parents)
        elapsed = (perf_counter() - start) * 1000
        output.append(
            dict(qid=q["qid"], top=top, ms=elapsed, scores=score(q["gold_chunks"], top))
        )
    return output, len(docs)


def generation(qs, answers):
    by = {a["qid"]: a for a in answers}
    require(
        len(by) == len(answers) == len(qs) and set(by) == {q["qid"] for q in qs},
        "incomplete answer run",
    )
    refusal, citations = [], []
    for q in qs:
        a = by[q["qid"]]
        require(
            type(a["refused"]) is bool
            and isinstance(a["cited_chunks"], list)
            and isinstance(a["answer"], str)
            and math.isfinite(a["seconds"])
            and a["seconds"] >= 0,
            q["qid"],
        )
        refusal.append(a["refused"] != q["answerable"])
        if q["answerable"] and not a["refused"]:
            cites = set(a["cited_chunks"])
            citations.append(bool(cites) and cites <= set(q["gold_chunks"]))
    return {
        "Refusal accuracy": mean(refusal),
        "Citation accuracy": mean(citations) if citations else None,
        "Citation denominator": len(citations),
        "Mean seconds": mean(a["seconds"] for a in answers),
    }


def report(modes, encoder=None):
    qs, corpus, adv, stats = load()
    lines = [
        "# Task 8 · BM25 retrieval",
        "",
        f"Input digest `{fingerprint([qs, corpus])}`",
        "",
        f"{stats['covered']} of {stats['eligible']} eligible articles covered. {len(adv)} challenge prompts excluded.",
        "All scores at rank 5. Search time is the median in ms for all 160 queries on one local run, excluding indexing.",
        "Legacy indexes four additional flagged articles and is excluded from the controlled comparison.",
        "",
        "|Method|Documents|Slice|N|" + "|".join(METRICS) + "|Median ms|",
        "|---" * (5 + len(METRICS)) + "|",
    ]
    for mode in modes:
        rows, size = run(qs, corpus, mode, encoder)
        for label, subset in [
            ("All", rows),
            ("Original", rows[:100]),
            ("Added", rows[100:]),
            ("Long targets", rows[100:108]),
            ("Tiny targets", rows[108:111]),
            ("New multi", rows[145:155]),
        ]:
            metrics = summary(subset)
            latency = f"{median(r['ms'] for r in rows):.3f}" if label == "All" else "—"
            lines.append(
                f"|{mode}|{size}|{label}|{sum(bool(r['scores']) for r in subset)}|"
                + "|".join(f"{metrics[k]:.4f}" for k in METRICS)
                + f"|{latency}|"
            )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--semantic-model", help="Local SentenceTransformer directory")
    parser.add_argument("--output", type=Path, default=HERE / "BASELINE.md")
    args = parser.parse_args()
    modes = ["legacy", *MODES]
    encoder = None
    if args.semantic_model:
        from sentence_transformers import SentenceTransformer

        encoder = SentenceTransformer(args.semantic_model, local_files_only=True)
        modes.append("semantic")
    args.output.write_text(report(modes, encoder), encoding="utf-8")
