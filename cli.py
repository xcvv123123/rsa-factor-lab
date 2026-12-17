#!/usr/bin/env python3
"""Reproducible command-line interface for batch jobs and single runs."""
import argparse
import json
from pathlib import Path

from factorlab.runner import validate_request, run_factor, run_batch
from factorlab.primes import generate_semiprime


def main():
    parser = argparse.ArgumentParser(description="RSA FactorLab 命令行")
    subs = parser.add_subparsers(dest="command", required=True)
    factor = subs.add_parser("factor", help="单次分解")
    factor.add_argument("n")
    factor.add_argument("--algorithm", default="adaptive")
    factor.add_argument("--seconds", type=float, default=5)
    factor.add_argument("--max-ops", type=int, default=200000)
    factor.add_argument("--seed", type=int, default=42)
    factor.add_argument("--trace", choices=["full", "sampled", "off"], default="sampled")
    generate = subs.add_parser("generate", help="确定性生成教学半素数")
    generate.add_argument("--bits", type=int, default=64)
    generate.add_argument("--profile", choices=["balanced", "close", "small", "smooth"], default="balanced")
    generate.add_argument("--seed", type=int, default=42)
    batch = subs.add_parser("batch", help="按 JSON 配置执行批量实验")
    batch.add_argument("config", type=Path)
    for sub in (factor, generate, batch):
        sub.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "factor":
            config = validate_request({"n":args.n, "algorithm":args.algorithm, "time_limit":args.seconds,
                                       "max_ops":args.max_ops, "seed":args.seed, "trace_mode":args.trace})
            result = run_factor(**{k:v for k,v in config.items() if k != "kind"})
        elif args.command == "generate":
            if not 8 <= args.bits <= 160 or not 0 <= args.seed < 2**32:
                parser.error("bits 范围 8–160，seed 范围 0–2^32−1")
            result = generate_semiprime(args.bits, args.profile, args.seed)
        else:
            config = json.loads(args.config.read_text(encoding="utf-8-sig"))
            config["kind"] = "batch"
            config = validate_request(config)
            result = run_batch(config)
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text+"\n", encoding="utf-8")
            print(f"Saved: {args.output}")
        else:
            print(text)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
