"""Measured arithmetic boundary shared by the educational factorization methods.

Counts describe calls to this boundary, not CPU instructions or the hidden
multiplications inside ``pow``. Timing includes Python/GMP dispatch; wall time
also includes instrumentation and algorithm bookkeeping. No memory estimator is
presented as a measurement of the integer backend's private allocations.
"""
from __future__ import annotations

from collections import Counter
import math
import random
import time
from typing import Any

try:
    import gmpy2 as _gmp
except ImportError:  # Optional acceleration; a working installation is not required.
    _gmp = None


class BudgetExceeded(RuntimeError):
    """The requested wall-clock or proxy-operation budget was reached."""


class Cancellation(RuntimeError):
    """The caller explicitly cancelled the experiment."""


def _json_safe(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return str(value) if abs(value) > 9_007_199_254_740_991 else value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


class ArithmeticProxy:
    def __init__(self, n: int, algorithm: str, time_limit: float = 5,
                 max_ops: int = 200000, seed: int = 42,
                 trace_mode: str = "sampled", trace_limit: int = 12000,
                 cancel=None, record_offset: int = 0):
        if int(n) < 2:
            raise ValueError("n must be at least 2")
        if not math.isfinite(float(time_limit)) or float(time_limit) <= 0:
            raise ValueError("time_limit must be positive and finite")
        if int(max_ops) < 1:
            raise ValueError("max_ops must be positive")
        if trace_mode not in {"full", "sampled", "off"}:
            raise ValueError("trace_mode must be full, sampled or off")
        self.n = int(n)
        self.algorithm = str(algorithm)
        self.rng = random.Random(int(seed))
        self.trace: list[dict] = []
        self.events: list[dict] = []
        self.counts: Counter = Counter()
        self.operations = 0
        self.time_limit = float(time_limit)
        self.max_ops = int(max_ops)
        self.trace_mode = trace_mode
        self.trace_limit = max(0, int(trace_limit))
        self.cancel = cancel
        self.record_offset = int(record_offset)
        self.started_ns = time.perf_counter_ns()
        self.arithmetic_ns = 0
        self.proxy_overhead_ns = 0
        self.estimated_peak_bytes = 0
        self.last_operation: dict | None = None
        self._last_retained = False
        self.backend = "gmpy2" if _gmp is not None else "python-int"

    def check(self) -> None:
        if self.cancel is not None:
            stopped = (self.cancel.is_set() if hasattr(self.cancel, "is_set")
                       else self.cancel() if callable(self.cancel) else bool(self.cancel))
            if stopped:
                raise Cancellation("experiment cancelled")
        if self.operations >= self.max_ops:
            raise BudgetExceeded("proxy operation limit reached")
        if (time.perf_counter_ns() - self.started_ns) / 1e9 >= self.time_limit:
            raise BudgetExceeded("wall-clock time limit reached")

    def _run(self, op: str, a: int, b: int | None, function, modulus=None) -> int:
        proxy_begin = time.perf_counter_ns()
        self.check()
        begin = time.perf_counter_ns()
        result = None
        error = None
        try:
            result = int(function())
        except (ArithmeticError, ValueError) as exc:
            error = exc
        end = time.perf_counter_ns()
        self.operations += 1
        self.counts[op] += 1
        self.arithmetic_ns += end - begin
        record = {
            "op_id": self.record_offset + self.operations,
            "algorithm": self.algorithm, "op": op,
            "a_bits": abs(int(a)).bit_length(),
            "b_bits": abs(int(b)).bit_length() if b is not None else 0,
            "result_bits": abs(result).bit_length() if result is not None else 0,
            "duration_ns": end - begin,
            "elapsed_ms": (end - self.started_ns) / 1e6,
            "a": str(a), "b": str(b) if b is not None else "",
            "result": str(result) if result is not None else "",
        }
        if error is not None:
            record["error"] = type(error).__name__
        if modulus is not None:
            record["modulus"] = str(modulus)
        operand_bits = record["a_bits"] + record["b_bits"] + record["result_bits"]
        self.estimated_peak_bytes = max(self.estimated_peak_bytes, (operand_bits + 7) // 8)
        selected = (self.trace_mode == "full" or
                    self.trace_mode == "sampled" and
                    (self.operations <= 256 or self.operations % 16 == 0))
        self._last_retained = selected and len(self.trace) < self.trace_limit
        if self._last_retained:
            self.trace.append(record)
        self.last_operation = record
        self.proxy_overhead_ns += time.perf_counter_ns() - proxy_begin - (end - begin)
        if error is not None:
            raise error
        return result

    def event(self, kind: str, **data) -> dict:
        event = {"kind": kind,
                 "op_id": self.record_offset + self.operations,
                 "elapsed_ms": (time.perf_counter_ns() - self.started_ns) / 1e6,
                 **_json_safe(data)}
        # A visual step always remains inspectable even if trace sampling omitted it.
        if self.last_operation is not None and not self._last_retained:
            event["operation"] = dict(self.last_operation)
        if len(self.events) < 960:
            self.events.append(event)
        elif kind in {"factor", "curve_end", "dependency", "finish"}:
            self.events[-1] = event
        return event

    def snapshot(self) -> dict:
        wall_ms = (time.perf_counter_ns() - self.started_ns) / 1e6
        return {
            "operations": self.operations, "counts": dict(self.counts),
            "duration_ms": wall_ms, "wall_ms": wall_ms,
            "arithmetic_ns": self.arithmetic_ns,
            "arithmetic_ms": self.arithmetic_ns / 1e6,
            "trace_overhead_ms": self.proxy_overhead_ns / 1e6,
            "estimated_peak_bytes": self.estimated_peak_bytes,
            "memory_estimate_semantics": "Maximum summed operand/result bit payload in one proxy call, rounded to bytes; a lower bound excluding allocation metadata, temporary buffers, trace and algorithm state",
            "overhead_semantics": "Measured proxy checks, timings and record construction; excludes event handling and algorithm bookkeeping",
            "trace_recorded": len(self.trace),
            "trace_dropped": self.operations - len(self.trace),
            "trace_mode": self.trace_mode, "trace_limit": self.trace_limit,
            "event_count": len(self.events), "backend": self.backend,
            "backend_note": "Optional gmpy2 available" if _gmp else "Python arbitrary-precision integers; gmpy2 unavailable",
            "count_semantics": "One count per arithmetic proxy call; powmod internals are opaque",
            "memory_note": "No backend memory allocation measurement; trace length is a record count",
        }

    def add(self, a, b):
        return self._run("add", a, b, lambda: _gmp.mpz(a) + b if _gmp else a + b)

    def sub(self, a, b):
        return self._run("sub", a, b, lambda: _gmp.mpz(a) - b if _gmp else a - b)

    def mul(self, a, b):
        return self._run("mul", a, b, lambda: _gmp.mpz(a) * b if _gmp else a * b)

    def floordiv(self, a, b):
        return self._run("floordiv", a, b, lambda: _gmp.mpz(a) // b if _gmp else a // b)

    def sqr(self, a):
        return self._run("sqr", a, None, lambda: _gmp.mpz(a) * a if _gmp else a * a)

    def mod(self, a, modulus=None):
        modulus = self.n if modulus is None else int(modulus)
        return self._run("mod", a, modulus, lambda: _gmp.mpz(a) % modulus if _gmp else a % modulus, modulus)

    def mulmod(self, a, b, modulus=None):
        modulus = self.n if modulus is None else int(modulus)
        return self._run("mulmod", a, b, lambda: (_gmp.mpz(a) * b) % modulus if _gmp else (a * b) % modulus, modulus)

    def sqrmod(self, a, modulus=None):
        modulus = self.n if modulus is None else int(modulus)
        return self._run("sqrmod", a, None, lambda: (_gmp.mpz(a) * a) % modulus if _gmp else (a * a) % modulus, modulus)

    def powmod(self, a, exponent, modulus=None):
        modulus = self.n if modulus is None else int(modulus)
        return self._run("powmod", a, exponent, lambda: _gmp.powmod(a, exponent, modulus) if _gmp else pow(a, exponent, modulus), modulus)

    def gcd(self, a, b=None):
        b = self.n if b is None else int(b)
        return self._run("gcd", a, b, lambda: _gmp.gcd(a, b) if _gmp else math.gcd(a, b))

    def isqrt(self, a):
        return self._run("isqrt", a, None, lambda: _gmp.isqrt(a) if _gmp else math.isqrt(a))

    def inv(self, a, modulus=None):
        modulus = self.n if modulus is None else int(modulus)
        def inverse():
            if _gmp:
                try:
                    result = _gmp.invert(a, modulus)
                except ZeroDivisionError as exc:
                    raise ValueError("inverse does not exist") from exc
                if not result:
                    raise ValueError("inverse does not exist")
                return result
            return pow(a, -1, modulus)
        return self._run("inv", a, modulus, inverse, modulus)
