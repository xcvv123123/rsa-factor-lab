import json
import math
import unittest

from factorlab.analysis import summarize, fit_complexity


class AnalysisTests(unittest.TestCase):
    def test_censored_runs_remain_in_denominator(self):
        rows = [dict(algorithm="rho", bits=32, profile="balanced", status=status,
                     elapsed_ms=elapsed, operations=operations)
                for status, elapsed, operations in [
                    ("factored", 10, 100), ("factored", 30, 300),
                    ("exhausted", 1000, 10000), ("prime", 1, 1)]]
        item = summarize(rows)[0]
        self.assertEqual(item["runs"], 4)
        self.assertEqual(item["successes"], 2)
        self.assertEqual(item["success_rate"], 0.5)
        self.assertEqual(item["median_ms"], 20)
        self.assertEqual(item["median_operations"], 200)
        self.assertAlmostEqual(item["t90_ms"], 28)
        self.assertEqual(item["censored_runs"], 1)
        self.assertEqual(item["prime_runs"], 1)

    def test_no_success_has_no_median(self):
        item = summarize([dict(algorithm="qs", bits=80, profile="balanced",
                               status="exhausted", elapsed_ms=5)])[0]
        self.assertIsNone(item["median_ms"])
        self.assertIsNone(item["t90_ms"])

    def test_metrics_fallback_and_separate_profiles(self):
        rows = [dict(algorithm="rho", bits=32, profile=profile, status="factored",
                     metrics={"elapsed_ms": 2, "operations": {"gcd": 2, "mul": 8}})
                for profile in ("balanced", "close")]
        result = summarize(rows)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["median_operations"], 10)

    def test_power_law_slope(self):
        rows = [dict(algorithm="rho", bits=bits, profile="balanced", status="factored",
                     elapsed_ms=2 ** (bits / 4)) for bits in (16, 24, 32, 40)]
        rows.append(dict(algorithm="rho", bits=48, profile="balanced", status="exhausted", elapsed_ms=1))
        item = fit_complexity(rows)[0]
        self.assertAlmostEqual(item["slope"], 0.25, places=10)
        self.assertAlmostEqual(item["r_squared"], 1)
        self.assertEqual(item["omitted_runs"], 1)
        self.assertEqual(len(item["extrapolations"]), 2)
        self.assertIn("不是安全强度", item["warning"])

    def test_fit_requires_three_distinct_widths(self):
        rows = [dict(algorithm="rho", bits=32, profile="balanced", status="factored",
                     elapsed_ms=3) for _ in range(5)]
        item = fit_complexity(rows)[0]
        self.assertIsNone(item["slope"])
        self.assertEqual(item["extrapolations"], [])

    def test_overflow_is_json_safe(self):
        rows = [dict(algorithm="trial", bits=bits, profile="balanced", status="factored",
                     elapsed_ms=math.exp(i * 20)) for i, bits in enumerate((16, 32, 48))]
        item = fit_complexity(rows)[0]
        self.assertIsNone(item["extrapolations"][0]["predicted_ms"])
        json.dumps(item, allow_nan=False)

    def test_invalid_timings_are_excluded(self):
        rows = [dict(algorithm="rho", bits=32, profile="balanced", status="factored",
                     elapsed_ms=value) for value in (float("inf"), float("nan"), -1)]
        self.assertIsNone(summarize(rows)[0]["median_ms"])
        json.dumps(summarize(rows), allow_nan=False)


if __name__ == "__main__":
    unittest.main()
