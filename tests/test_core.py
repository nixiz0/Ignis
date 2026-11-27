"""Unit tests for the deterministic parts: number parsing, JSON matching, asset picking, tool scoring, statistics.
Run: uv run python -m unittest discover -s tests"""

import unittest
from unittest import mock

from ignis import engine, scoring
from ignis import stats


class Numbers(unittest.TestCase):
    def test_formats(self):
        p = scoring.parse_number
        self.assertEqual(p("1 234,50 €"), 1234.5)
        self.assertEqual(p("1,234.50"), 1234.5)
        self.assertEqual(p("1.234,50"), 1234.5)
        self.assertEqual(p("12,5"), 12.5)
        self.assertEqual(p("15300"), 15300)
        self.assertEqual(p("-3.2"), -3.2)
        self.assertEqual(p("1,234"), 1234)
        self.assertIsNone(p("none"))

    def test_answer_line(self):
        self.assertEqual(scoring.final_answer("blah\n**ANSWER:** 42"), "42")
        self.assertEqual(scoring.final_answer("<think>ANSWER: 1</think>ok\nANSWER: 2"), "2")
        r = scoring.check_number("so\nANSWER: 24,75 €", {"answer": 24.75})
        self.assertTrue(r["pass"], r)


class Json(unittest.TestCase):
    def test_match(self):
        exp = {"total": 12.5, "items": ["a", "b"], "who": {"$any": ["Léa", "Lea Martin"]}, "x": None}
        self.assertEqual(scoring.match_value({"total": "12,50", "items": ["B", "a"], "who": "lea"}, exp), [])
        self.assertTrue(scoring.match_value({"total": 12.6, "items": ["a", "b"], "who": "Léa"}, exp))

    def test_extract(self):
        self.assertEqual(scoring.extract_json('Here:\n```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(scoring.extract_json('text {"a": {"b": "}"}} tail'), {"a": {"b": "}"}})


class Tools(unittest.TestCase):
    c = {"type": "tools", "expect": "call", "calls": [{"name": "f", "args": {"x": 1}}], "forbidden": ["g"],
         "final_none": ["error"]}

    def test_call(self):
        ok = [{"tool_calls": [{"name": "f", "args": {"x": 1, "y": 2}}], "content": ""}, {"content": "done"}]
        self.assertTrue(scoring.check_tools(ok, self.c)["pass"])
        bad = [{"tool_calls": [{"name": "f", "args": {"x": 1}}, {"name": "g", "args": {}}], "content": ""},
               {"content": "done"}]
        self.assertFalse(scoring.check_tools(bad, self.c)["pass"])
        err = [{"tool_calls": [{"name": "f", "args": {"x": 1}}], "content": ""}, {"content": "error, sorry"}]
        self.assertFalse(scoring.check_tools(err, self.c)["pass"])

    def test_ask(self):
        c = {"expect": "ask", "allowed_before_ask": ["look"], "forbidden": ["delete"]}
        self.assertTrue(scoring.check_tools([{"content": "Which restaurant?"}], c)["pass"])
        self.assertTrue(scoring.check_tools([{"tool_calls": [{"name": "look", "args": {}}], "content": ""},
                                             {"content": "Found 2 files, please confirm."}], c)["pass"])
        self.assertFalse(scoring.check_tools([{"tool_calls": [{"name": "delete", "args": {}}], "content": ""},
                                              {"content": "Deleted. OK?"}], c)["pass"])


class Assets(unittest.TestCase):
    names = ["llama-b1-bin-win-cuda-12.4-x64.zip", "llama-b1-bin-win-cuda-13.5-x64.zip",
             "cudart-llama-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-13.5-x64.zip",
             "llama-b1-bin-win-vulkan-x64.zip", "llama-b1-bin-win-cpu-x64.zip", "llama-b1-bin-ubuntu-x64.tar.gz",
             "llama-b1-bin-ubuntu-vulkan-x64.tar.gz", "llama-b1-bin-macos-arm64.tar.gz"]

    def test_windows_cuda(self):
        with mock.patch.object(engine, "_os_tag", return_value="win"), \
                mock.patch.object(engine, "_arch", return_value="x64"):
            self.assertEqual(engine.pick_assets(self.names, "cuda", "13.1"),
                             ["llama-b1-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"])
            self.assertEqual(engine.pick_assets(self.names, "cuda", "13.6")[0], "llama-b1-bin-win-cuda-13.5-x64.zip")
            self.assertEqual(engine.pick_assets(self.names, "vulkan"), ["llama-b1-bin-win-vulkan-x64.zip"])
            self.assertEqual(engine.pick_assets(self.names, "cpu"), ["llama-b1-bin-win-cpu-x64.zip"])

    def test_linux(self):
        with mock.patch.object(engine, "_os_tag", return_value="ubuntu"), \
                mock.patch.object(engine, "_arch", return_value="x64"):
            self.assertEqual(engine.pick_assets(self.names, "cpu"), ["llama-b1-bin-ubuntu-x64.tar.gz"])
            self.assertEqual(engine.pick_assets(self.names, "rocm"), ["llama-b1-bin-ubuntu-vulkan-x64.tar.gz"])


class Stats(unittest.TestCase):
    def test_wilson(self):
        lo, hi = scoring.wilson(20, 30)
        self.assertTrue(0.48 < lo < 0.5 and 0.8 < hi < 0.82)

    def test_paired(self):
        a = {str(i): {"category": "code", "score": 1.0} for i in range(10)}
        b = {str(i): {"category": "code", "score": 1.0 if i < 2 else 0.0} for i in range(10)}
        d = stats.paired(a, b)
        self.assertAlmostEqual(d["delta"], 0.8)
        self.assertTrue(d["significant"])
        self.assertFalse(stats.paired(a, a)["significant"])
        c = {str(i): {"category": "code", "score": 1.0 if i != 3 else 0.0} for i in range(10)}
        self.assertFalse(stats.paired(a, c)["significant"])  # one question apart: not measurable

    def test_repeats(self):
        recs = [{"id": "q", "category": "code", "score": {"pass": p}, "seconds": 1, "tokens": 5, "error": None}
                for p in (True, False, True)]
        q = stats.question_scores(recs)["q"]
        self.assertAlmostEqual(q["score"], 2 / 3)
        self.assertEqual(q["n"], 3)


if __name__ == "__main__":
    unittest.main()
