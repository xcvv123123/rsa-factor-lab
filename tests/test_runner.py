import json
import unittest

from factorlab.runner import run_factor, run_batch, validate_request, decimal_integer


class RunnerTests(unittest.TestCase):
    def test_validated_product_and_metrics(self):
        result = run_factor("1022117", "rho", time_limit=2, max_ops=10000, trace_mode="full")
        self.assertEqual(result["status"], "factored")
        self.assertEqual(int(result["factors"][0])*int(result["factors"][1]), 1022117)
        self.assertTrue(result["verified"])
        self.assertEqual(result["metrics"]["operations"], sum(result["metrics"]["counts"].values()))
        self.assertEqual(result["metrics"]["operations"], len(result["trace"]))
        ids = [r["op_id"] for r in result["trace"]]
        self.assertEqual(ids, list(range(1, len(ids)+1)))
        json.dumps(result, allow_nan=False)

    def test_prime_is_not_factored(self):
        result = run_factor("1009")
        self.assertEqual(result["status"], "prime")
        self.assertFalse(result["verified"])
        self.assertEqual(result["factors"], [])

    def test_scheduler_shared_budget(self):
        for algorithm in ("adaptive", "round_robin"):
            result = run_factor(str(1000000007*2000000011), algorithm, time_limit=1, max_ops=100)
            self.assertLessEqual(result["metrics"]["operations"], 100)
            ids = [r["op_id"] for r in result["trace"]]
            self.assertEqual(ids, sorted(set(ids)))
            self.assertIn(result["status"], ("exhausted", "not_found"))

    def test_cancellation_and_trace_off(self):
        self.assertEqual(run_factor("1022117", cancel=lambda: True)["status"], "cancelled")
        result = run_factor("1022117", "fermat", trace_mode="off")
        self.assertEqual(result["trace"], [])
        self.assertGreater(result["metrics"]["operations"], 0)

    def test_batch_reuses_same_inputs(self):
        config = validate_request({"kind":"batch", "bits":[32], "profiles":["small"],
                                   "algorithms":["adaptive", "round_robin"], "repeats":2,
                                   "time_limit":.2, "max_ops":10000, "trace_mode":"off"})
        result = run_batch(config)
        self.assertEqual(len(result["rows"]), 4)
        for index in (0, 2):
            self.assertEqual(result["rows"][index]["n"], result["rows"][index+1]["n"])
            self.assertEqual(result["rows"][index]["seed"], result["rows"][index+1]["seed"])
        self.assertEqual(len(result["samples"]), 2)
        json.dumps(result, allow_nan=False)

    def test_bad_inputs(self):
        for n in ("", "-3", "1", "1e8", "１２３", True, [], str(2**512)):
            with self.assertRaises(ValueError):
                decimal_integer(n)
        for body in ({"n":"15","time_limit":float("nan")}, {"n":"15","max_ops":True},
                     {"n":"15","algorithm":"missing"}, {"n":"15","params":{"brent":1}}):
            with self.assertRaises(ValueError):
                validate_request(body)

    def test_last_batch_run_cancellation_is_propagated(self):
        config = validate_request({"kind":"batch", "bits":[64], "profiles":["balanced"],
                                   "algorithms":["trial"], "time_limit":1})
        checks = 0
        def cancel():
            nonlocal checks
            checks += 1
            return checks >= 5
        result = run_batch(config, cancel=cancel)
        self.assertTrue(result["cancelled"])
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(result["rows"][0]["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
