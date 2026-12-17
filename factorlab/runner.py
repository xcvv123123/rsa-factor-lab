"""Budgeted experiment orchestration. All numbers crossing the API use decimal strings."""
from __future__ import annotations

from collections import Counter
import math
import time
from typing import Callable

from .algorithms import ALGORITHMS
from .arithmetic import ArithmeticProxy, BudgetExceeded, Cancellation
from .primes import is_prime, generate_semiprime
from .analysis import summarize, fit_complexity


def decimal_integer(value, name="n", minimum=2, max_bits=512):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"{name} 必须为十进制整数字符串")
    text = str(value).strip()
    if not text or len(text) > 160 or not text.isascii() or not text.isdecimal():
        raise ValueError(f"{name} 必须为不含符号的十进制整数")
    n = int(text)
    if n < minimum or n.bit_length() > max_bits:
        raise ValueError(f"{name} 须不小于 {minimum}，且不超过 {max_bits} 位二进制")
    return n


def bounded_number(value, name, low, high, integer=False):
    if isinstance(value, bool):
        raise ValueError(f"{name} 必须为数值")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} 必须为数值") from None
    if not math.isfinite(number) or not low <= number <= high:
        raise ValueError(f"{name} 范围为 {low}–{high}")
    if integer and number != int(number):
        raise ValueError(f"{name} 必须为整数")
    return int(number) if integer else number


def validate_options(body):
    opts = {
        "time_limit": bounded_number(body.get("time_limit", 5), "时间预算(秒)", .02, 30),
        "max_ops": bounded_number(body.get("max_ops", 200000), "运算预算", 20, 2000000, True),
        "seed": bounded_number(body.get("seed", 42), "随机种子", 0, 2**32-1, True),
        "trace_mode": body.get("trace_mode", "sampled"),
    }
    if opts["trace_mode"] not in ("full", "sampled", "off"):
        raise ValueError("trace_mode 必须为 full / sampled / off")
    params = body.get("params", {})
    if not isinstance(params, dict):
        raise ValueError("params 必须为对象")
    opts["params"] = {
        "B1": bounded_number(params.get("B1", 1000), "B1", 10, 50000, True),
        "curves": bounded_number(params.get("curves", 12), "曲线数", 1, 100, True),
        "brent": params.get("brent", True),
    }
    if not isinstance(opts["params"]["brent"], bool):
        raise ValueError("brent 必须为布尔值")
    return opts


def validate_request(body):
    if not isinstance(body, dict):
        raise ValueError("请求须为 JSON 对象")
    opts = validate_options(body)
    if body.get("kind", "single") == "batch":
        bits = body.get("bits", [64, 80, 96])
        profiles = body.get("profiles", ["balanced", "small"])
        algorithms = body.get("algorithms", ["rho", "adaptive"])
        repeats = bounded_number(body.get("repeats", 1), "重复数", 1, 10, True)
        if not isinstance(bits, list) or not 1 <= len(bits) <= 7:
            raise ValueError("位宽列表须有 1–7 项")
        bits = list(dict.fromkeys(bounded_number(b, "位宽", 8, 160, True) for b in bits))
        if not isinstance(profiles, list) or not profiles or any(p not in ("balanced", "small", "close", "smooth") for p in profiles):
            raise ValueError("样本类型无效")
        if not isinstance(algorithms, list) or not algorithms or any(a not in (*ALGORITHMS, "adaptive", "round_robin") for a in algorithms):
            raise ValueError("算法列表无效")
        profiles, algorithms = list(dict.fromkeys(profiles)), list(dict.fromkeys(algorithms))
        total = len(bits)*len(profiles)*len(algorithms)*repeats
        if total > 120:
            raise ValueError("每批最多 120 次实验，请缩小位宽/算法/重复数")
        return dict(kind="batch", bits=bits, profiles=profiles, algorithms=algorithms, repeats=repeats, **opts)
    if body.get("kind", "single") != "single":
        raise ValueError("未知实验类型")
    n = decimal_integer(body.get("n"))
    algorithm = body.get("algorithm", "adaptive")
    if algorithm not in (*ALGORITHMS, "adaptive", "round_robin"):
        raise ValueError("未知算法")
    return dict(kind="single", n=str(n), algorithm=algorithm, **opts)


def _schedule(algorithm, bits):
    if algorithm in ALGORITHMS:
        return [(algorithm, 1.0)]
    if algorithm == "round_robin":
        return [(a, 1/7) for a in ALGORITHMS]
    # Short probes screen characteristic weaknesses, then allocate the remaining
    # budget according to bit length. Each failure updates available budget.
    if bits <= 80:
        return [("trial", .04), ("fermat", .08), ("pminus1", .12), ("pplus1", .08),
                ("rho", .42), ("ecm", .16), ("qs", .10)]
    return [("trial", .03), ("fermat", .07), ("pminus1", .12), ("pplus1", .08),
            ("rho", .22), ("ecm", .23), ("qs", .25)]


def run_factor(n, algorithm="adaptive", time_limit=5, max_ops=200000, seed=42,
               trace_mode="sampled", params=None, cancel=None):
    n = decimal_integer(n)
    start = time.perf_counter()
    counts, operations, arithmetic_ms, overhead_ms, peak = Counter(), 0, 0., 0., 0
    traces, events, attempts = [], [], []
    factor, status, dropped, backend = None, "not_found", 0, "python-int"
    params = params or {}
    cancelled = lambda: bool(cancel and cancel())
    if cancelled():
        status = "cancelled"
    elif is_prime(n, seed=seed):
        status = "prime"
    else:
        schedule = _schedule(algorithm, n.bit_length())
        for index, (alg, weight) in enumerate(schedule):
            if cancelled():
                status = "cancelled"
                break
            remaining = time_limit - (time.perf_counter()-start)
            remaining_ops = max_ops - operations
            if remaining <= 0 or remaining_ops <= 0:
                status = "exhausted"
                break
            remaining_weights = sum(w for _, w in schedule[index:])
            fraction = weight / remaining_weights
            seconds = max(.001, remaining*fraction)
            op_budget = max(1, int(remaining_ops*fraction))
            proxy = ArithmeticProxy(n, alg, time_limit=seconds, max_ops=op_budget,
                                    seed=seed+index, trace_mode=trace_mode,
                                    trace_limit=max(200, 12000//len(schedule)),
                                    cancel=cancelled, record_offset=operations)
            attempt_start = time.perf_counter()
            attempt_status, found = "not_found", None
            try:
                found = ALGORITHMS[alg]["func"](proxy, params)
                if found is not None:
                    found = int(found)
                    if 1 < found < n and n % found == 0:
                        attempt_status = "factored"
                    else:
                        raise ArithmeticError("算法返回了无效因子")
            except BudgetExceeded:
                attempt_status = "exhausted"
            except Cancellation:
                attempt_status = "cancelled"
            summary = proxy.snapshot()
            backend = summary.get("backend", backend)
            attempt_ms = (time.perf_counter()-attempt_start)*1000
            attempts.append({"algorithm": alg, "status": attempt_status,
                             "elapsed_ms": attempt_ms, "operations": proxy.operations,
                             "time_budget": seconds, "operation_budget": op_budget,
                             "seed": seed+index})
            # Normalize attempt-relative times to the experiment time line.
            offset_ms = (attempt_start-start)*1000
            for record in proxy.trace:
                record["elapsed_ms"] = record.get("elapsed_ms", 0)+offset_ms
            for event in proxy.events:
                event.setdefault("algorithm", alg)
                event["elapsed_ms"] = event.get("elapsed_ms", 0)+offset_ms
                if "operation" in event:
                    event["operation"]["elapsed_ms"] = event["operation"].get("elapsed_ms", 0)+offset_ms
            traces.extend(proxy.trace)
            events.extend(proxy.events)
            counts.update(proxy.counts)
            operations += proxy.operations
            arithmetic_ms += summary.get("arithmetic_ms", 0)
            overhead_ms += summary.get("trace_overhead_ms", 0)
            peak = max(peak, summary.get("estimated_peak_bytes", 0))
            dropped += summary.get("trace_dropped", 0)
            status = attempt_status
            if attempt_status == "factored":
                factor = found
                break
            if attempt_status == "cancelled":
                break
        else:
            status = "exhausted" if any(a["status"] == "exhausted" for a in attempts) else "not_found"
    factors = sorted([factor, n//factor]) if factor else []
    elapsed_ms = (time.perf_counter()-start)*1000
    return {
        "n": str(n), "bits": n.bit_length(), "algorithm": algorithm, "status": status,
        "factors": [str(f) for f in factors],
        "factor_primality": [is_prime(f, seed=seed) for f in factors],
        "verified": bool(factors and factors[0]*factors[1] == n),
        "elapsed_ms": elapsed_ms, "arithmetic_ms": arithmetic_ms,
        "metrics": {"operations": operations, "counts": dict(counts),
                    "estimated_peak_bytes": peak, "trace_overhead_ms": overhead_ms},
        "trace": traces, "events": events, "attempts": attempts,
        "trace_truncated": dropped > 0, "trace_dropped": dropped, "trace_mode": trace_mode,
        "seed": seed, "backend": backend, "params": params,
        "time_limit": time_limit, "max_ops": max_ops,
        "notes": ["运算数统计代理调用；模幂内部的乘法不拆分计数。",
                  "内存为运算数位宽估算，非进程峰值内存。",
                  "素性预检不计入代理运算，但计入墙钟时间。",
                  "分解输出为两个约数，可能仍为合数；素性字段使用 Miller–Rabin 检验。"],
    }


def run_batch(config, progress: Callable | None = None, cancel=None):
    rows, samples, total = [], [], len(config["bits"])*len(config["profiles"])*config["repeats"]*len(config["algorithms"])
    begin = time.perf_counter()
    for bits in config["bits"]:
        for profile in config["profiles"]:
            for repeat in range(config["repeats"]):
                if cancel and cancel():
                    return _batch_result(rows, samples, config, begin, True)
                sample_seed = (config["seed"]+bits*1009+repeat*9176+
                               ("balanced", "close", "small", "smooth").index(profile)*65537) % 2**32
                sample = generate_semiprime(bits, profile=profile, seed=sample_seed)
                samples.append(sample)
                for algorithm in config["algorithms"]:
                    if cancel and cancel():
                        return _batch_result(rows, samples, config, begin, True)
                    result = run_factor(sample["n"], algorithm, config["time_limit"],
                                        config["max_ops"], sample_seed, config["trace_mode"],
                                        config["params"], cancel)
                    # Batch retains compact reproducible rows; large traces are
                    # obtained by rerunning the exact seed/parameters as single.
                    row = {k:v for k,v in result.items() if k not in ("trace", "events")}
                    row.update(profile=profile, repeat=repeat+1, sample_seed=sample_seed)
                    rows.append(row)
                    if progress:
                        progress(len(rows), total)
                    if result["status"] == "cancelled":
                        return _batch_result(rows, samples, config, begin, True)
    return _batch_result(rows, samples, config, begin, False)


def _batch_result(rows, samples, config, begin, cancelled):
    return {"rows": rows, "samples": samples, "summary": summarize(rows),
            "fits": fit_complexity(rows), "config": config, "cancelled": cancelled,
            "elapsed_ms": (time.perf_counter()-begin)*1000,
            "notes": ["同一位宽/类型/重复的所有算法使用相同 n 与 seed。",
                      "批量实验保留汇总；按相同 n、seed 和参数可单独重跑获得 trace。",
                      "时间截断包含计量开销；过小时间预算下随机算法重跑路径可能因机器负载不同而变化。"]}
