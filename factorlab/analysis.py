"""Conditional success statistics and explicitly limited toy-scale regression."""

from __future__ import annotations

from collections import defaultdict
import math
from statistics import median
import sys


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        result = float(value)
    except (OverflowError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _elapsed(row):
    metrics = row.get("metrics") or {}
    return _finite_number(row.get("elapsed_ms", metrics.get("elapsed_ms")))


def _operations(row):
    metrics = row.get("metrics") or {}
    value = row.get("operations", metrics.get("operations"))
    if isinstance(value, dict):
        if "total" in value:
            return _finite_number(value["total"])
        values = [_finite_number(v) for v in value.values()]
        return sum(v for v in values if v is not None) if values else None
    return _finite_number(value)


def _percentile(values, fraction):
    if not values:
        return None
    values = sorted(values)
    position = (len(values) - 1) * fraction
    left, right = math.floor(position), math.ceil(position)
    return values[left] + (values[right] - values[left]) * (position - left)


def _group_key(row, with_bits=True):
    prefix = (str(row.get("algorithm", "unknown")), str(row.get("profile", "unspecified")))
    if with_bits:
        bits = row.get("bits")
        if isinstance(bits, bool) or not isinstance(bits, int) or bits < 1:
            raise ValueError("实验行的 bits 必须是正整数")
        return prefix + (bits,)
    return prefix


def summarize(rows) -> list[dict]:
    """Group all runs; duration quantiles are conditional on factoring success.

    A prime classification is not a successful factorization.  Exhausted runs
    are right-censored observations and remain in the success-rate denominator.
    """
    groups = defaultdict(list)
    for row in rows:
        groups[_group_key(row)].append(row)
    results = []
    for (algorithm, profile, bits), group in sorted(groups.items()):
        successes = [r for r in group if r.get("status") == "factored"]
        durations = [value for r in successes if (value := _elapsed(r)) is not None and value >= 0]
        operations = [value for r in successes if (value := _operations(r)) is not None and value >= 0]
        censored = sum(r.get("status") in ("exhausted", "timeout", "timed_out") for r in group)
        results.append({
            "algorithm": algorithm, "bits": bits, "profile": profile,
            "runs": len(group), "successes": len(successes),
            "success_rate": len(successes) / len(group),
            "median_ms": median(durations) if durations else None,
            "t50_ms": _percentile(durations, 0.5), "t90_ms": _percentile(durations, 0.9),
            "median_operations": median(operations) if operations else None,
            "censored_runs": censored,
            "cancelled_runs": sum(r.get("status") == "cancelled" for r in group),
            "prime_runs": sum(r.get("status") == "prime" for r in group),
            "not_found_runs": sum(r.get("status") == "not_found" for r in group),
            "successful_timing_samples": len(durations),
            "quantile_scope": "仅成功分解运行的条件分位数；所有运行均计入成功率分母。",
            "censoring_note": "exhausted/timeout 为受预算限制的右删失记录；不将预算当作成功耗时。"
        })
    return results


def _safe_exp(value):
    if value > math.log(sys.float_info.max):
        return None
    try:
        result = math.exp(value)
    except OverflowError:
        return None
    return result if math.isfinite(result) else None


def _critical_t(df):
    table = [None, 12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365,
             2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131,
             2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069,
             2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042]
    return table[df] if df <= 30 else 1.96


def fit_complexity(rows) -> list[dict]:
    """Fit log(milliseconds) = intercept + slope * bits * log(2).

    This is a descriptive regression on width-wise successful-run medians.  It
    does not estimate the work factor of production RSA or model censoring.
    """
    groups = defaultdict(list)
    for row in rows:
        _group_key(row)  # Validate widths before silently discarding a row.
        groups[_group_key(row, with_bits=False)].append(row)
    output = []
    warning = ("仅用成功样本各位宽中位耗时拟合；忽略删失会产生幸存者偏差。"
               "结构化教学样本不能代表通用 RSA。1024/2048 位远距离外推仅演示模型失真，"
               "不是安全强度或破解时间估计；区间仅含回归残差与采样不确定性，不含算法/硬件/结构变化。")
    for (algorithm, profile), group in sorted(groups.items()):
        widths = defaultdict(list)
        omitted = 0
        for row in group:
            elapsed = _elapsed(row)
            if row.get("status") != "factored" or elapsed is None or elapsed <= 0:
                omitted += 1
                continue
            widths[row["bits"]].append(elapsed)
        points = [{"bits": bits, "median_ms": median(values), "successes": len(values)}
                  for bits, values in sorted(widths.items())]
        item = {"algorithm": algorithm, "profile": profile, "slope": None,
                "r_squared": None, "points": points, "extrapolations": [],
                "omitted_runs": omitted, "warning": warning,
                "model": "ln(t_ms) = intercept + slope × bits × ln(2)",
                "reference_slope": 0.25,
                "reference_note": "平衡半素数上 Pollard ρ 的 O(n^(1/4)) 为启发式操作数量参照，非通用算法定律。"}
        if len(points) < 3:
            item["warning"] = "至少需要 3 个不同位宽的正耗时成功样本；当前不拟合。" + warning
            output.append(item)
            continue
        xs = [point["bits"] * math.log(2) for point in points]
        ys = [math.log(point["median_ms"]) for point in points]
        count = len(xs)
        xmean, ymean = sum(xs) / count, sum(ys) / count
        sxx = sum((x - xmean) ** 2 for x in xs)
        slope = sum((x - xmean) * (y - ymean) for x, y in zip(xs, ys)) / sxx
        intercept = ymean - slope * xmean
        residual = sum((y - intercept - slope * x) ** 2 for x, y in zip(xs, ys))
        total = sum((y - ymean) ** 2 for y in ys)
        r_squared = max(0.0, min(1.0, 1 - residual / total)) if total > 0 else (1.0 if residual < 1e-24 else 0.0)
        variance = residual / (count - 2)
        item.update(slope=slope, intercept=intercept, r_squared=r_squared,
                    fitted_min_bits=points[0]["bits"], fitted_max_bits=points[-1]["bits"])
        for bits in (1024, 2048):
            x = bits * math.log(2)
            predicted = intercept + slope * x
            standard_error = math.sqrt(max(0.0, variance * (1 + 1 / count + (x - xmean) ** 2 / sxx)))
            margin = _critical_t(count - 2) * standard_error
            item["extrapolations"].append({
                "bits": bits, "predicted_ms": _safe_exp(predicted),
                "lower_ms": _safe_exp(predicted - margin), "upper_ms": _safe_exp(predicted + margin),
                "log10_ms": predicted / math.log(10),
                "log10_lower_ms": (predicted - margin) / math.log(10),
                "log10_upper_ms": (predicted + margin) / math.log(10),
                "interval": "95% model prediction interval in log-time, approximate",
                "overflow_note": "超出浮点范围的数值置 null，请使用 log10_ms。"
            })
        output.append(item)
    return output
