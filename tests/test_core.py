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


class MaxContext(unittest.TestCase):
    """fit's largest context: whole model in GPU memory, then GPU + RAM, never past the model's trained context."""
    facts = {"kv_bytes_per_token": 64 * 1024, "context_max": 131072, "moe": False}  # 1 GiB per 16k tokens

    def test_limits(self):
        from ignis.fit import COMPUTE_OVERHEAD_GIB, GPU_HEADROOM, estimate, max_context
        budget = {"gpu_memory_gib": 12.0, "ram_gib": 32.0}
        m = max_context(6 * 2**30, self.facts, budget)
        free_gib = 12.0 * GPU_HEADROOM - 6 - COMPUTE_OVERHEAD_GIB
        self.assertEqual(m["fits_gpu"], int(free_gib * 16384) // 1024 * 1024)
        self.assertEqual(m["gpu_plus_ram"], 131072)  # capped by the model, not by memory
        self.assertEqual(m["model_max"], 131072)
        # consistent with the verdict: at fits_gpu it fits, one step above it does not
        self.assertEqual(estimate(6 * 2**30, self.facts, budget, ctx=m["fits_gpu"])["verdict"], "fits_gpu")
        self.assertNotEqual(estimate(6 * 2**30, self.facts, budget, ctx=m["fits_gpu"] + 1024)["verdict"], "fits_gpu")

    def test_too_big_and_no_gpu(self):
        from ignis.fit import max_context
        self.assertEqual(max_context(20 * 2**30, self.facts, {"gpu_memory_gib": 12.0, "ram_gib": 32.0})["fits_gpu"], 0)
        m = max_context(6 * 2**30, self.facts, {"gpu_memory_gib": 0, "ram_gib": 16.0})
        self.assertIsNone(m["fits_gpu"])
        self.assertEqual(m["gpu_plus_ram"], int((16 - 4 - 6 - 0.8) * 16384) // 1024 * 1024)



class Safety(unittest.TestCase):
    """Things found by simulated user journeys: each one would silently corrupt results or touch user files."""

    def setUp(self):
        import os
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(prefix="ignis-safety-")
        self._env = mock.patch.dict(os.environ, {"IGNIS_HOME": self.tmp.name})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self.tmp.cleanup()

    def test_sampling_keys(self):
        from ignis.cli import _sampling
        self.assertEqual(_sampling("temperature=1.0, repetition_penalty=1.05;top_k=20"),
                         {"temp": 1.0, "repeat_penalty": 1.05, "top_k": 20})
        for bad in ("temp=1,frequency_penalty=0.5", "temp", "top_p=high"):
            with self.assertRaises(SystemExit):
                _sampling(bad)

    def test_profile_weights(self):
        import argparse
        import json
        from ignis.cli import cmd_profile
        from ignis.util import home
        cmd_profile(argparse.Namespace(lang="fr", weights="code=3,tools=2,summary=0", notes=None, keep=1, json=True))
        prof = json.loads((home() / "profile.json").read_text(encoding="utf-8"))
        self.assertEqual(prof["weights"], {"code": 3.0, "tools": 2.0, "summary": 0.0})

    def test_helper_files_are_not_models(self):
        from ignis.hf import file_kind
        self.assertEqual(file_kind("MTP/mtp-Qwen3.8-27B-Q4_K_M.gguf"), "helper")
        self.assertEqual(file_kind("mtp-gemma-4-12b-it.gguf"), "helper")
        self.assertEqual(file_kind("dspark-Inkling-Q8_0.gguf"), "helper")
        self.assertEqual(file_kind("imatrix_unsloth.gguf"), "helper")
        self.assertEqual(file_kind("mmproj-F16.gguf"), "projector")
        self.assertEqual(file_kind("Qwen3.8-27B-UD-Q4_K_XL.gguf"), "model")
        self.assertEqual(file_kind("Q4_K_M/Qwen3-235B-A22B-Q4_K_M-00001-of-00003.gguf"), "model")

    def test_launcher_keeps_dots(self):
        from pathlib import Path
        from ignis import server
        with mock.patch.object(server, "build_cmd", return_value=["llama-server", "-m", "x.gguf"]):
            p = server.launcher({"model": "qwen3.5-9b-q4_k_m"}, Path(self.tmp.name) / "start-qwen3.5-9b")
        self.assertIn(p.name, ("start-qwen3.5-9b.bat", "start-qwen3.5-9b.sh"))

    def test_cleanup_never_deletes_user_files(self):
        from pathlib import Path
        from ignis import models
        from ignis.util import sub
        mine = sub("models") / "pub__repo" / "Model-Q4_K_M.gguf"
        mine.parent.mkdir(parents=True)
        mine.write_bytes(b"x")
        theirs = Path(self.tmp.name) / "elsewhere" / "Model-Q4_K_M.gguf"  # same name, the user's own file
        theirs.parent.mkdir()
        theirs.write_bytes(b"y")
        with mock.patch.object(models, "read_metadata", return_value={}),                 mock.patch.object(models, "model_facts", return_value={}):
            a = models._register([str(mine)], repo="pub/repo", quant="Q4_K_M", downloaded=True)
            b = models.register_local(str(theirs))
            # a "downloaded" claim for a file outside Ignis's folder is not trusted either
            c = models._register([str(theirs)], repo="pub/repo", quant="Q4_K_M", downloaded=True)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(b["id"], c["id"])
        self.assertFalse(c["downloaded_by_ignis"])
        dry = models.cleanup(keep=[])
        self.assertEqual(dry["delete"], [a["id"]])
        self.assertEqual([Path(x) for x in dry["files_to_delete"]], [mine])
        models.cleanup(keep=[], apply=True)
        self.assertFalse(mine.exists())
        self.assertTrue(theirs.exists())

    def test_stale_pid_is_not_killed(self):
        from ignis import server
        from ignis.util import state_tx
        import os
        with state_tx() as s:
            s["server"] = {"pid": os.getpid()}  # this test process: not a llama-server
        with mock.patch.object(server.subprocess, "run", wraps=server.subprocess.run) as run:
            server.stop()
        self.assertFalse(any("taskkill" in str(c.args) for c in run.call_args_list))

    def test_storage_on_another_disk(self):
        """Big files move with `ignis storage`; the user's data stays home; earlier downloads stay Ignis's."""
        from pathlib import Path
        from ignis import models
        from ignis.util import home, set_storage, sub
        big1, big2 = Path(self.tmp.name) / "D1", Path(self.tmp.name) / "D2"
        with self.assertRaises(SystemExit):
            set_storage("relative/folder")
        set_storage(str(big1))
        self.assertEqual(sub("models").resolve(), (big1 / "models").resolve())
        self.assertEqual(sub("runs").resolve(), (home() / "runs").resolve())
        f = sub("models") / "pub__repo" / "M-Q4_K_M.gguf"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"x")
        with mock.patch.object(models, "read_metadata", return_value={}), \
                mock.patch.object(models, "model_facts", return_value={}):
            m = models._register([str(f)], repo="pub/repo", quant="Q4_K_M", downloaded=True)
        self.assertTrue(m["downloaded_by_ignis"])
        set_storage(str(big2))
        self.assertEqual(models.cleanup(keep=[])["delete"], [m["id"]])
        set_storage(None)
        self.assertEqual(sub("models").resolve(), (home() / "models").resolve())

    def test_status_and_machine_changes(self):
        import argparse
        import contextlib
        import io
        import json
        from ignis import cli
        from ignis.util import home

        def run(fn, **kw):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                fn(argparse.Namespace(json=True, **kw))
            return json.loads(buf.getvalue())

        self.assertTrue(run(cli.cmd_status)["first_time"])
        machine = lambda gpu: {"os": {"system": "Windows", "release": "11"}, "cpu": {"name": "CPU"},
                               "ram": {"total_gib": 31.9}, "gpus": [{"name": gpu, "vram_gib": 12.0, "driver": "1"}]}
        (home() / "probe.json").write_text(json.dumps(machine("RTX 3060")), encoding="utf-8")
        with mock.patch("ignis.probe.probe", return_value=machine("RTX 5070")):
            p = run(cli.cmd_probe)
        self.assertEqual(list(p["since_last_probe"]["changed"]), ["gpu"])  # same memory and driver: not listed
        with mock.patch("ignis.probe.probe", return_value=machine("RTX 5070")):
            p2 = run(cli.cmd_probe)
        self.assertEqual(p2["since_last_probe"]["changed"], {})
        self.assertEqual(p2["last_change"]["changed"]["gpu"]["before"], ["RTX 3060"])  # a 2nd probe keeps it
        (home() / "notes.md").write_text("# Ignis notes\n", encoding="utf-8")
        st = run(cli.cmd_status)
        self.assertFalse(st["first_time"])
        self.assertTrue(st["notes"].endswith("notes.md"))
        self.assertEqual(st["machine"]["gpu"], ["RTX 5070"])
        self.assertEqual(st["machine"]["last_change"]["changed"]["gpu"]["now"], ["RTX 5070"])


if __name__ == "__main__":
    unittest.main()
