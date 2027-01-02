"""Offline benchmark runs must preserve previously recorded evidence."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

from bench import run_bench


class OfflineArtifactsTest(unittest.TestCase):
    args = ["--offline", "--bots", "1", "--calls", "2", "--fuzz-reps", "1"]

    def test_default_runs_leave_the_recorded_pair_alone(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            original = os.getcwd()
            try:
                os.chdir(tmp)
                recorded = Path("bench/results/offline.json")
                recorded.parent.mkdir(parents=True)
                recorded.write_text("original")
                for _ in range(2):
                    run_bench.main(self.args)
                self.assertEqual(recorded.read_text(), "original")
                runs = list(Path("probe-run").glob("*/offline.json"))
                self.assertEqual(len(runs), 2)
                for run in runs:
                    self.assertIn("fuzz-k0", json.loads(run.read_text())["methods"])
                    self.assertIn("2 bot calls", run.with_suffix(".md").read_text())
            finally:
                os.chdir(original)

    def test_explicit_out_rejects_even_a_partial_pair(self):
        for name in ("offline.json", "offline.md"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                old = Path(tmp, name)
                old.write_text("previous result")
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
                    run_bench.main(self.args + ["--out", tmp])
                self.assertEqual(err.exception.code, 2)
                self.assertEqual(list(Path(tmp).iterdir()), [old])
                self.assertEqual(old.read_text(), "previous result")

    def test_empty_offline_experiments_fail_before_creating_artifacts(self):
        for option, value in (("--bench", "handwritten"), ("--calls", "-1"),
                              ("--calls", "0"), ("--bots", "0"), ("--fuzz-reps", "0")):
            with self.subTest(option=option, value=value), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp, "trial")
                errors = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as err:
                        run_bench.main(self.args + [option, value, "--out", str(out)])
                self.assertEqual(err.exception.code, 2)
                self.assertIn(option, errors.getvalue())
                self.assertFalse(out.exists())
