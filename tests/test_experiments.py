import subprocess
import sys
import tempfile
import unittest
from experiments import run_ablations
from cross_validate import _run_tool


class ExperimentTests(unittest.TestCase):
    def test_metering_ablation_keeps_same_arithmetic_path(self):
        result = run_ablations(bits=16, repeats=2, seed=42)
        for seed in (42, 43):
            group = [r for r in result["rows"] if r["seed"] == seed and r["brent"]]
            self.assertEqual(len(group), 4)
            self.assertEqual(len({r["n"] for r in group}), 1)
            self.assertEqual(len({r["factor"] for r in group}), 1)
            self.assertEqual(len({r["budget_operations"] for r in group}), 1)
            self.assertTrue(all(r["status"] == "factored" for r in group))
            self.assertIsNone(next(r for r in group if r["variant"] == "brent_budget_only")["metrics"])

    def test_external_tool_runner_capture_and_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            result = _run_tool([sys.executable, "-c", "print('FACTOR:101')"], None, directory, 2)
            self.assertEqual(result.returncode, 0)
            self.assertIn("FACTOR:101", result.stdout)
            with self.assertRaises(subprocess.TimeoutExpired):
                _run_tool([sys.executable, "-c", "import time; time.sleep(30)"], None, directory, .05)


if __name__ == "__main__":
    unittest.main()
