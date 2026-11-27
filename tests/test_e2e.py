"""End-to-end: benchmark -> grading -> comparison -> report, against a fake model server (no GPU needed).
Run: uv run python -m unittest discover -s tests"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="ignis-e2e-")
        os.environ["IGNIS_HOME"] = cls.tmp.name
        os.environ["IGNIS_NO_GPU_MONITOR"] = "1"
        import fake_server
        cls.good, cls.good_url = fake_server.serve("good")
        cls.bad, cls.bad_url = fake_server.serve("bad")

    @classmethod
    def tearDownClass(cls):
        cls.good.shutdown()
        cls.bad.shutdown()
        os.environ.pop("IGNIS_HOME", None)
        cls.tmp.cleanup()

    def test_pipeline(self):
        from ignis import bench, compare, report, tasks

        quick = tasks.select("quick")
        cfg = {"think": "on", "sampling": {"temp": 1.0}, "parallel": 4, "label": "Fake · reference answers"}
        good = bench.run(dict(cfg), tier="quick", base_url=self.good_url, api_model="fake-model", run_name="good")
        self.assertTrue(good["complete"])
        self.assertEqual(good["total"], len([t for t in quick if t["check"]["type"] != "judge"]))
        self.assertEqual(good["score"], 1.0, "every reference answer must pass through the real pipeline")

        bad_cfg = dict(cfg, think="off", label="Fake · wrong answers")
        bad = bench.run(bad_cfg, tier="quick", base_url=self.bad_url, api_model="fake-model", run_name="bad",
                        repeat=2)
        self.assertEqual(bad["repeats"], 2)
        self.assertLess(bad["score"], 0.5)

        a = compare.analyse("quick")
        self.assertEqual(len(a["families"]), 1)
        f = a["families"][0]["findings"][0]
        self.assertEqual(f["axis"], "reasoning")
        self.assertTrue(f["overall"]["significant"])
        self.assertTrue(a["routing"])

        # resume: nothing left to answer, same result
        again = bench.run(dict(cfg), tier="quick", base_url=self.good_url, api_model="fake-model", run_name="good")
        self.assertEqual(again["score"], 1.0)

        self.assertEqual(bench.rescore("good")[0]["score"], 1.0)
        page = report.build(open_browser=False, lang="fr")
        html = page.read_text(encoding="utf-8")
        self.assertIn("Ce qui compte vraiment", html)
        self.assertIn("Fake · reference answers", html)
        data = json.loads(page.with_name("results.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["runs"]), 2)


if __name__ == "__main__":
    unittest.main()
