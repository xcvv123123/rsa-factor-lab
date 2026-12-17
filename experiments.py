#!/usr/bin/env python3
"""Run the specified ablations; results are measured, never prefilled."""
import argparse
import json
from pathlib import Path
import platform
import time

from factorlab.algorithms import ALGORITHMS
from factorlab.arithmetic import ArithmeticProxy, BudgetExceeded, Cancellation
from factorlab.primes import generate_semiprime
from factorlab.runner import run_batch, validate_request
from factorlab.analysis import summarize, fit_complexity


class BudgetOnlyProxy(ArithmeticProxy):
    """Disable detailed instrumentation, retain a fair bounded algorithm run.

    Same arithmetic and same random source; only total budget counting and
    deadline checks remain. This intentionally has no per-operation times,
    operation-kind counters, trace objects, visual events or memory estimate.
    """
    def _run(self, op, a, b, function, modulus=None):
        self.check()
        self.operations += 1
        return int(function())

    def event(self, kind, **data):
        return {"kind":kind, "op_id":self.record_offset+self.operations}


def run_ablations(bits=40, repeats=10, seed=42):
    rows = []
    variants = [("brent_full", True, "full"), ("floyd_full", False, "full"),
                ("brent_sampled", True, "sampled"), ("brent_off", True, "off"),
                ("brent_budget_only", True, "budget_only")]
    for repeat in range(repeats):
        sample = generate_semiprime(bits, "balanced", seed+repeat)
        # Rotate order to reduce systematic warm-up/ordering effects.
        ordered = variants[repeat%len(variants):]+variants[:repeat%len(variants)]
        for variant, brent, mode in ordered:
            proxy_type = BudgetOnlyProxy if mode == "budget_only" else ArithmeticProxy
            proxy = proxy_type(int(sample["n"]), "rho", time_limit=1, max_ops=200000,
                               seed=seed+repeat, trace_mode="off" if mode == "budget_only" else mode)
            begin = time.perf_counter()
            factor, status = None, "not_found"
            try:
                factor = ALGORITHMS["rho"]["func"](proxy, {"brent":brent})
                if factor is not None:
                    if not 1 < factor < int(sample["n"]) or int(sample["n"]) % factor:
                        raise ArithmeticError("invalid factor in ablation")
                    status = "factored"
            except BudgetExceeded:
                status = "exhausted"
            wall_ms = (time.perf_counter()-begin)*1000
            rows.append({"n":sample["n"], "bits":bits, "profile":"balanced", "repeat":repeat+1,
                         "seed":seed+repeat, "variant":variant, "brent":brent, "status":status,
                         "factor":str(factor) if factor else None, "elapsed_ms":wall_ms,
                         "budget_operations":proxy.operations, "backend":proxy.backend,
                         "time_limit":1, "max_ops":200000,
                         "metrics":proxy.snapshot() if mode != "budget_only" else None})
    return {"rows":rows, "environment":{"python":platform.python_version(), "platform":platform.platform()},
            "notes":["同一 seed 的所有变体使用同一整数、同一随机路径；轮转变体顺序。",
                     "budget_only 关闭逐操作详细计量和事件，但保留总预算检查，仍存在函数调用与预算计数开销。",
                     "trace=off 仅关闭操作记录，仍统计所有代理计数和操作时间，不等于关闭详细计量。",
                     "本实验属于本机实现开销对比，不推断普遍速度比；预算耗尽的样本不得当作成功计时。"]}


def run_benchmarks(seed=42):
    """Reproduce the bundled 378-run protocol in nine valid-size batches."""
    rows, samples = [], []
    start = time.perf_counter()
    protocol = {"bits":[64,80,96,112,128,144,160], "profiles":["balanced","small"],
                "repeats":3, "seed":seed, "time_limit":.08, "max_ops":30000,
                "trace_mode":"off", "B1":1000, "curves":12, "brent":True}
    for algorithm in [*ALGORITHMS, "adaptive", "round_robin"]:
        config = validate_request({"kind":"batch", **{k:v for k,v in protocol.items() if k not in ("B1","curves","brent")},
                                   "algorithms":[algorithm], "params":{"B1":1000,"curves":12,"brent":True}})
        result = run_batch(config)
        rows.extend(result["rows"])
        if not samples:
            samples = result["samples"]
        print(f"{algorithm}: {len(result['rows'])} runs", flush=True)
    return {"rows":rows, "samples":samples, "summary":summarize(rows), "fits":fit_complexity(rows),
            "protocol":protocol, "environment":{"python":platform.python_version(),"platform":platform.platform()},
            "elapsed_ms":(time.perf_counter()-start)*1000,
            "notes":["分成 9 个 42 次任务，符合 Web 每任务 120 次上限。",
                     "seed 可复现输入与预算足够时的随机路径，实际耗时及按时间截断的结果会随机器负载变化。"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["ablation", "benchmark"], default="ablation")
    parser.add_argument("--bits", type=int, default=40)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 16 <= args.bits <= 64 or not 1 <= args.repeats <= 30 or not 0 <= args.seed <= 2**32-31:
        parser.error("bits=16..64，repeats=1..30，seed=0..2^32-31")
    if args.output is None:
        args.output = Path("data/ablation_metering.json" if args.suite == "ablation" else "data/benchmark.json")
    result = run_ablations(args.bits, args.repeats, args.seed) if args.suite == "ablation" else run_benchmarks(args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(f"Saved {len(result['rows'])} measured runs to {args.output}")


if __name__ == "__main__":
    main()
