"""Mathematical and instrumentation regression tests (stdlib unittest)."""
import json
import math
import threading
import unittest

from factorlab.algorithms import ALGORITHMS, _ec_add, _lucas_v, _tonelli_shanks
from factorlab.arithmetic import ArithmeticProxy, BudgetExceeded, Cancellation
from factorlab.primes import generate_semiprime, is_prime


class AlgorithmTests(unittest.TestCase):
    def test_each_algorithm_finds_a_factor(self):
        examples = {
            "trial": (1009 * 1013, {}),
            "fermat": (1000003 * 1000033, {}),
            "rho": (10007 * 10009, {}),
            "pminus1": (257 * 1009, {"B1": 256}),
            "pplus1": (1019 * 1237, {"B1": 50, "retries": 12}),
            "ecm": (1009 * 104729, {"B1": 100, "curves": 30}),
            "qs": (1009 * 1237, {"B": 100}),
        }
        for name, (n, params) in examples.items():
            with self.subTest(algorithm=name):
                proxy = ArithmeticProxy(n, name, time_limit=10, max_ops=300000)
                factor = ALGORITHMS[name]["func"](proxy, params)
                self.assertIsNotNone(factor)
                self.assertGreater(factor, 1)
                self.assertLess(factor, n)
                self.assertEqual(n % factor, 0)
                self.assertEqual(sum(proxy.counts.values()), proxy.operations)
                self.assertTrue(any(event["kind"] == "factor" for event in proxy.events))

    def test_every_algorithm_handles_even_composites(self):
        for name, spec in ALGORITHMS.items():
            with self.subTest(algorithm=name):
                self.assertEqual(spec["func"](ArithmeticProxy(202, name), {}), 2)

    def test_fermat_and_qs_perfect_square(self):
        for name in ("fermat", "qs"):
            self.assertEqual(ALGORITHMS[name]["func"](ArithmeticProxy(1009**2, name), {}), 1009)

    def test_floyd_and_brent_are_both_real_factorizations(self):
        for brent in (False, True):
            proxy = ArithmeticProxy(10007 * 10009, "rho", seed=17)
            factor = ALGORITHMS["rho"]["func"](proxy, {"brent": brent})
            self.assertIn(factor, (10007, 10009))
            phases = {e.get("phase") for e in proxy.events}
            self.assertIn("batch" if brent else "floyd", phases)

    def test_seed_reproduces_algorithm_path(self):
        paths = []
        for _ in range(2):
            proxy = ArithmeticProxy(10007 * 10009, "rho", seed=19, trace_mode="full")
            ALGORITHMS["rho"]["func"](proxy, {})
            paths.append([(r["op"], r["a"], r["b"], r["result"]) for r in proxy.trace])
        self.assertEqual(paths[0], paths[1])

    def test_lucas_ladder_against_direct_recurrence(self):
        for parameter in (3, 7, 13):
            n = 1009 * 1013
            values = [2, parameter]
            for _ in range(2, 41):
                values.append((parameter * values[-1] - values[-2]) % n)
            for index in range(41):
                proxy = ArithmeticProxy(n, "pplus1", trace_mode="off")
                self.assertEqual(_lucas_v(proxy, parameter, index), values[index] % n)

    def test_tonelli_shanks_roots(self):
        for prime in (2, 3, 5, 13, 17, 41, 97):
            for value in range(prime):
                proxy = ArithmeticProxy(1009, "qs", trace_mode="off")
                root = _tonelli_shanks(proxy, value, prime)
                residues = {x*x % prime for x in range(prime)}
                if value in residues:
                    self.assertIsNotNone(root)
                    self.assertEqual(root*root % prime, value)
                else:
                    self.assertIsNone(root)

    def test_ecm_addition_matches_known_curve(self):
        # y²=x³+2x+3 mod 97, 2*(3,6)=(80,10).
        proxy = ArithmeticProxy(97, "ecm")
        self.assertEqual(_ec_add(proxy, (3, 6), (3, 6), 2), (80, 10))
        self.assertIsNone(_ec_add(proxy, (3, 6), (3, 91), 2))

    def test_qs_dependencies_are_actual_congruences(self):
        n = 1009 * 1237
        proxy = ArithmeticProxy(n, "qs", time_limit=10)
        factor = ALGORITHMS["qs"]["func"](proxy, {"B": 100})
        dependencies = [e for e in proxy.events if e["kind"] == "dependency"]
        self.assertTrue(dependencies)
        for event in dependencies:
            self.assertTrue(event["congruence"])
            self.assertEqual(pow(int(event["X"]), 2, n), pow(int(event["Y"]), 2, n))
        self.assertEqual(n % factor, 0)
        self.assertGreater(proxy.counts["floordiv"], 0)
        records = {row["op_id"]: row for row in proxy.trace}
        for event in proxy.events:
            if event["kind"] == "relation":
                linked = event.get("operation", records.get(event["op_id"]))
                self.assertIsNotNone(linked)
                self.assertEqual(linked["result"], event["Q"])

    def test_qs_combines_several_relations_through_elimination(self):
        # This input requires a dependency across several parity rows, rather
        # than merely finding one already-square Q(x).
        n = 4679 * 1091
        proxy = ArithmeticProxy(n, "qs", time_limit=5, max_ops=20000)
        factor = ALGORITHMS["qs"]["func"](proxy, {"B": 100})
        self.assertIn(factor, (4679, 1091))
        dependencies = [e for e in proxy.events if e["kind"] == "dependency"]
        self.assertTrue(any(len(e["rows"]) > 1 for e in dependencies))
        self.assertTrue(any(e["kind"] == "eliminate" for e in proxy.events))

    def test_ecm_recovers_factor_from_noninvertible_denominator(self):
        n = 1009 * 104729
        proxy = ArithmeticProxy(n, "ecm", seed=42, time_limit=5, max_ops=20000)
        factor = ALGORITHMS["ecm"]["func"](proxy, {"B1": 100, "curves": 30})
        self.assertIn(factor, (1009, 104729))
        outcomes = [e for e in proxy.events if e["kind"] == "curve_end"]
        self.assertTrue(any(e["outcome"] == "factor_from_denominator" for e in outcomes))


class PrimeTests(unittest.TestCase):
    def test_known_primes_and_composites(self):
        for p in (2, 3, 97, 1009, 104729, 2147483647, 2305843009213693951):
            self.assertTrue(is_prime(p), p)
        for n in (-1, 0, 1, 4, 49, 341, 561, 1105, 3215031751, 341550071728321):
            self.assertFalse(is_prime(n), n)

    def test_profiles_have_exact_bits_and_reproducible_factors(self):
        for bits in (16, 64, 96, 128, 160):
            for profile in ("balanced", "close", "small", "smooth"):
                with self.subTest(bits=bits, profile=profile):
                    result = generate_semiprime(bits, profile, 42)
                    self.assertEqual(result, generate_semiprime(bits, profile, 42))
                    n, p, q = (int(result[key]) for key in ("n", "p", "q"))
                    self.assertEqual(n, p*q)
                    self.assertEqual(n.bit_length(), bits)
                    self.assertNotEqual(p, q)
                    self.assertTrue(is_prime(p) and is_prime(q))
                    if profile == "small":
                        self.assertLessEqual(p.bit_length(), 16)
                    if profile == "close":
                        self.assertLess(q - p, 3000)
                    if profile == "smooth" and p.bit_length() >= 8:
                        residue = p - 1
                        for divisor in range(2, 98):
                            while residue % divisor == 0:
                                residue //= divisor
                        self.assertEqual(residue, 1)

    def test_smooth_profile_is_covered_by_default_stage1_bound(self):
        for bits in (64, 80, 96, 112, 128, 144, 160):
            for seed in (0, 1, 2, 42, 43):
                result = generate_semiprime(bits, "smooth", seed)
                p = ArithmeticProxy(int(result["n"]), "pminus1", time_limit=5, max_ops=50000)
                factor = ALGORITHMS["pminus1"]["func"](p, {"B1": 1000})
                self.assertIsNotNone(factor, (bits, seed))
                self.assertEqual(int(result["n"]) % factor, 0)


class ArithmeticTests(unittest.TestCase):
    def test_arithmetic_and_exact_counts(self):
        p = ArithmeticProxy(101, "test", trace_mode="full")
        self.assertEqual(p.add(10, 20), 30)
        self.assertEqual(p.sub(10, 20), -10)
        self.assertEqual(p.mul(10, 20), 200)
        self.assertEqual(p.sqr(12), 144)
        self.assertEqual(p.mod(202), 0)
        self.assertEqual(p.mulmod(12, 12), 43)
        self.assertEqual(p.sqrmod(12), 43)
        self.assertEqual(p.powmod(2, 100), 1)
        self.assertEqual(p.gcd(202), 101)
        self.assertEqual(p.isqrt(144), 12)
        self.assertEqual(p.inv(2), 51)
        self.assertEqual(p.operations, 11)
        self.assertEqual(len(p.trace), 11)
        summary = p.snapshot()
        self.assertGreaterEqual(summary["trace_overhead_ms"], 0)
        self.assertGreater(summary["estimated_peak_bytes"], 0)
        self.assertEqual(p.trace[7]["modulus"], "101")

    def test_inverse_failure_is_counted_and_traced(self):
        p = ArithmeticProxy(15, "ecm", trace_mode="full")
        with self.assertRaises(ValueError):
            p.inv(3)
        self.assertEqual(p.counts["inv"], 1)
        self.assertIn("error", p.trace[-1])

    def test_trace_caps_do_not_change_counts_or_event_links(self):
        p = ArithmeticProxy(101, "test", trace_mode="sampled", trace_limit=1, record_offset=17)
        for i in range(400):
            p.sqr(i)
        event = p.event("test", large=2**100)
        self.assertEqual(len(p.trace), 1)
        self.assertEqual(p.operations, 400)
        self.assertEqual(p.counts["sqr"], 400)
        self.assertEqual(event["op_id"], 417)
        self.assertEqual(event["operation"]["op_id"], 417)
        self.assertEqual(event["large"], str(2**100))
        self.assertEqual(event["operation"]["result"], str(399**2))
        json.dumps(p.trace + p.events)

    def test_operation_budget_is_exact(self):
        p = ArithmeticProxy(101, "trial", max_ops=3)
        for _ in range(3):
            p.mod(10, 3)
        with self.assertRaises(BudgetExceeded):
            p.mod(10, 3)
        self.assertEqual(p.operations, 3)

    def test_wall_budget_and_cancellation_even_without_trace(self):
        p = ArithmeticProxy(101, "trial", time_limit=1e-12, trace_mode="off")
        with self.assertRaises(BudgetExceeded):
            p.add(1, 2)
        stop = threading.Event()
        p = ArithmeticProxy(101, "trial", trace_mode="off", cancel=stop)
        stop.set()
        with self.assertRaises(Cancellation):
            p.add(1, 2)
        self.assertEqual(p.operations, 0)


if __name__ == "__main__":
    unittest.main()
