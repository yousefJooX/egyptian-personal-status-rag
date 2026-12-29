import copy
import math
import unittest

import benchmark as b


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qs, cls.docs, cls.adv, cls.stats = b.load()

    def test_coverage(self):
        self.assertEqual(
            self.stats, dict(covered=126, eligible=185, decrees=27, distant=10)
        )
        self.assertEqual(len(self.adv), 12)

    def test_bad_inputs(self):
        for i, field, value in [
            (0, "question", "x"),
            (100, "gold_chunks", ["law25_1920_a003"]),
            (101, "question", self.qs[100]["question"] + "؟"),
            (134, "reference_answer", "خطأ (مادة 18)"),
            (148, "reference_answer", "خطأ (مادة 67)"),
            (154, "answerable", False),
            (159, "type", "multi"),
        ]:
            with self.subTest(i=i, field=field), self.assertRaises(ValueError):
                qs = copy.deepcopy(self.qs)
                qs[i][field] = value
                b.validate(qs, self.docs, self.adv)

    def test_gold_on_ranks_two_and_four(self):
        s = b.score(["a", "b"], ["x", "a", "z", "b", "w"])
        self.assertEqual(
            [s[k] for k in ["Recall", "Precision", "MRR", "MAP", "Full", "Hit"]],
            [1, 0.4, 0.5, 0.5, 1, 1],
        )
        self.assertAlmostEqual(
            s["nDCG"], (1 / math.log2(3) + 1 / math.log2(5)) / (1 + 1 / math.log2(3))
        )

    def test_cutoff(self):
        s = b.score(["a", "b"], ["x", "a", "y", "z", "w", "b"])
        self.assertEqual((s["Recall"], s["MAP"], s["Full"]), (0.5, 0.25, 0))
        self.assertEqual(sum(b.score(["a"], ["x"]).values()), 0)
        self.assertEqual(b.score([], ["a"]), {})

    def test_deduplicate_before_cutoff(self):
        parents = dict(enumerate("aaaabcdef"))
        self.assertEqual(
            b.ranked([dict(chunk_id=i) for i in parents], parents), list("abcde")
        )

    def test_index_isolation(self):
        live = {c["id"] for c in self.docs if not c["repealed"]}
        for mode in b.MODES:
            parts = b.build(self.docs, mode)
            self.assertEqual({p["parent_chunk_id"] for p in parts}, live)
            self.assertEqual(len(parts), len({p["id"] for p in parts}))
            if mode in ("fixed", "sliding", "lsa"):
                self.assertTrue(all(0 < len(p["text"].split()) <= 80 for p in parts))

    def test_window_tail(self):
        for n in [1, 79, 80, 81, 140, 141, 480]:
            for step in [60, 80]:
                words = list(map(str, range(n)))
                parts = list(b.windows(words, 80, step))
                self.assertEqual(set(" ".join(parts).split()), set(words))
                self.assertEqual(len(parts), 1 + math.ceil(max(0, n - 80) / step))

    def test_generation(self):
        qs = [self.qs[0], self.qs[-1]]
        a = [
            dict(
                qid=q["qid"],
                refused=not q["answerable"],
                answer="text",
                seconds=1,
                cited_chunks=q["gold_chunks"],
            )
            for q in qs
        ]
        self.assertEqual(b.generation(qs, a)["Citation accuracy"], 1)
        a[0]["cited_chunks"] = ["unknown"]
        self.assertEqual(b.generation(qs, a)["Citation accuracy"], 0)
        a[0]["refused"] = True
        self.assertIsNone(b.generation(qs, a)["Citation accuracy"])
        self.assertEqual(b.generation(qs, a)["Refusal accuracy"], 0.5)
        with self.assertRaises(ValueError):
            b.generation(qs, a[:1])

    def test_regression(self):
        baseline = (b.HERE / "BASELINE.md").read_text(encoding="utf8")
        self.assertIn(b.fingerprint([self.qs, self.docs]), baseline)
        for mode in ["legacy", *b.MODES]:
            rows, size = b.run(self.qs, self.docs, mode)
            self.assertTrue(all(len(set(r["top"])) == 5 for r in rows))
            self.assertEqual(sum(bool(r["scores"]) for r in rows), 145)
            metrics = b.summary(rows)
            if mode != "lsa":
                self.assertIn(
                    f"|{mode}|{size}|All|145|"
                    + "|".join(f"{v:.4f}" for v in metrics.values())
                    + "|",
                    baseline,
                )

    def test_dashboard(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(b.HERE / "dashboard.py"), default_timeout=45).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[1].value, "145")
        app.sidebar.selectbox[0].select("Tiny targets")
        app.sidebar.selectbox[1].select("sliding").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[1].value, "3")
        app.radio[0].set_value("Partial").run()
        self.assertFalse(app.exception)
