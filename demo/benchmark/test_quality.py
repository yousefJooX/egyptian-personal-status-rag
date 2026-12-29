import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from demo.dataset_quality.validate_quality import HERE, validate


class Quality(unittest.TestCase):
    def test_sidecars(self):
        version, records, evidence, review = validate()
        self.assertEqual((len(records), len(evidence), len(review)), (160, 8, 160))
        self.assertEqual(version["current"], "1.2")

    def test_fail_closed(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "demo/dataset_quality"
            shutil.copytree(HERE, dest)
            for path in ["demo/data/test_set.json", "data/chunks.json"]:
                target = Path(tmp) / path
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(HERE.parents[1] / path, target)
            p = dest / "gold_evidence.json"
            d = json.loads(p.read_text(encoding="utf8"))
            d[0]["start"] += 1
            p.write_text(json.dumps(d), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "evidence drift"):
                validate(dest)
            shutil.copyfile(HERE / p.name, p)
            p = dest / "review_status.csv"
            with p.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            rows[1][1] = "approved"
            with p.open("w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows(rows)
            with self.assertRaises(ValueError):
                validate(dest)

    def test_review_queues(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(
            str(HERE.parent / "benchmark/dashboard.py"), default_timeout=45
        ).run()
        for label, size in [
            ("Extension", 60),
            ("Refusals", 15),
            ("All records", 160),
            ("Long evidence", 8),
        ]:
            next(s for s in app.selectbox if s.label == "Review queue").select(
                label
            ).run()
            self.assertFalse(app.exception)
            ids = next(s for s in app.selectbox if s.label == "Review ID")
            self.assertEqual(len(ids.options), size)
