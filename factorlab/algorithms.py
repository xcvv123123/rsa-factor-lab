"""Seven independent educational factorization implementations.

ECM and p±1 implement stage 1. QS is a genuine single-polynomial quadratic
sieve, with smooth relation collection and binary Gaussian elimination; it is
not an implementation of production SIQS. Arithmetic on candidate integers
goes through ArithmeticProxy. Indices, bit masks and sieve bookkeeping use
ordinary Python integers.
"""
from __future__ import annotations

import math

from .arithmetic import ArithmeticProxy
from .primes import primes_up_to


def _parameter(params, key, default, minimum=1, maximum=100000):
    return max(minimum, min(maximum, int(params.get(key, default))))


def _even(proxy):
    return 2 if proxy.n > 2 and proxy.mod(proxy.n, 2) == 0 else None


def _factor(proxy, factor, **data):
    if factor is not None and 1 < factor < proxy.n:
        proxy.event("factor", factor=str(factor), cofactor=str(proxy.n // factor), **data)
        return int(factor)
    return None


def trial(proxy: ArithmeticProxy, params: dict) -> int | None:
    """Odd trial divisors through floor(sqrt(n))."""
    even = _even(proxy)
    if even:
        return _factor(proxy, even)
    bound = proxy.isqrt(proxy.n)
    divisor = 3
    iteration = 0
    while divisor <= bound:
        remainder = proxy.mod(proxy.n, divisor)
        iteration += 1
        if iteration <= 8 or iteration % 128 == 0:
            proxy.event("trial_step", divisor=str(divisor), remainder=str(remainder), iteration=iteration)
        if remainder == 0:
            return _factor(proxy, divisor)
        divisor = proxy.add(divisor, 2)
    return None


def fermat(proxy: ArithmeticProxy, params: dict) -> int | None:
    """Search n = a²-b²; this method favors nearby odd factors."""
    even = _even(proxy)
    if even:
        return _factor(proxy, even)
    a = proxy.isqrt(proxy.n)
    if proxy.sqr(a) < proxy.n:
        a = proxy.add(a, 1)
    iteration = 0
    while True:
        delta = proxy.sub(proxy.sqr(a), proxy.n)
        b = proxy.isqrt(delta)
        is_square = proxy.sqr(b) == delta
        if iteration <= 8 or iteration % 128 == 0 or is_square:
            proxy.event("fermat_step", a=str(a), b=str(b), delta=str(delta),
                        square=is_square, iteration=iteration)
        if is_square:
            return _factor(proxy, proxy.sub(a, b))
        a = proxy.add(a, 1)
        iteration += 1


def rho(proxy: ArithmeticProxy, params: dict) -> int | None:
    """Pollard rho, Brent batching by default and optional Floyd ablation."""
    even = _even(proxy)
    if even:
        return _factor(proxy, even)
    n = proxy.n
    if n <= 3:
        return None
    batch = _parameter(params, "batch", 32, maximum=256)
    retries = _parameter(params, "retries", 12, maximum=100)
    limit = _parameter(params, "iterations", 1000000, maximum=10000000)
    use_brent = params.get("brent", True)
    for attempt in range(retries):
        y = proxy.rng.randrange(1, n)
        c = proxy.rng.randrange(1, n)
        iteration = 0
        proxy.event("rho_start", attempt=attempt + 1, c=str(c), seed_point=str(y),
                    variant="Brent" if use_brent else "Floyd")
        def step(value):
            nonlocal iteration
            iteration += 1
            return proxy.mod(proxy.add(proxy.sqrmod(value), c))
        if not use_brent:
            x = y
            while iteration < limit:
                x = step(x)
                y = step(step(y))
                g = proxy.gcd(abs(proxy.sub(x, y)))
                if iteration <= 24 or iteration % 48 == 0 or g != 1:
                    proxy.event("rho_step", x=str(x), y=str(y), g=str(g),
                                iteration=iteration, phase="floyd", attempt=attempt + 1)
                if 1 < g < n:
                    return _factor(proxy, g)
                if g == n:
                    break
            continue
        r, g = 1, 1
        x = ys = y
        while g == 1 and iteration < limit:
            x = y
            for _ in range(r):
                y = step(y)
            k = 0
            while k < r and g == 1:
                ys = y
                product = 1
                block_size = min(batch, r - k)
                for _ in range(block_size):
                    y = step(y)
                    difference = abs(proxy.sub(x, y))
                    product = proxy.mulmod(product, difference)
                g = proxy.gcd(product)
                proxy.event("rho_step", x=str(x), y=str(y), g=str(g),
                            iteration=iteration, phase="batch", attempt=attempt + 1,
                            batch=block_size, r=r)
                k += block_size
            r *= 2
        if g == n:
            while iteration < limit:
                ys = step(ys)
                g = proxy.gcd(abs(proxy.sub(x, ys)))
                proxy.event("rho_step", x=str(x), y=str(ys), g=str(g),
                            iteration=iteration, phase="backtrack", attempt=attempt + 1)
                if g > 1:
                    break
        if 1 < g < n:
            return _factor(proxy, g)
    return None


def _prime_powers(bound):
    for prime in primes_up_to(bound):
        power = prime
        while power * prime <= bound:
            power *= prime
        yield prime, power


def pminus1(proxy: ArithmeticProxy, params: dict) -> int | None:
    """Pollard p-1 stage 1 with exponent lcm(1,...,B1)."""
    even = _even(proxy)
    if even:
        return _factor(proxy, even)
    if proxy.n <= 3:
        return None
    bound = _parameter(params, "B1", 2000, minimum=2)
    for attempt in range(_parameter(params, "retries", 5, maximum=30)):
        value = 2 if attempt == 0 else proxy.rng.randrange(2, proxy.n)
        g = proxy.gcd(value)
        if 1 < g < proxy.n:
            return _factor(proxy, g)
        for index, (prime, power) in enumerate(_prime_powers(bound)):
            value = proxy.powmod(value, power)
            g = proxy.gcd(proxy.sub(value, 1))
            if index < 8 or index % 16 == 0 or g != 1:
                proxy.event("pminus_step", stage=1, B1=bound, prime=prime,
                            multiplier=power, value=str(value), g=str(g), attempt=attempt + 1)
            if 1 < g < proxy.n:
                return _factor(proxy, g)
            if g == proxy.n:
                break
    return None


def _lucas_v(proxy, parameter, index):
    """V_index(P,1) by a binary ladder: V_2m=V_m²-2.

    V_(2m+1)=V_m*V_(m+1)-P; both adjacent values are retained.
    """
    left, right = 2, proxy.mod(parameter)
    for bit in bin(index)[2:]:
        cross = proxy.mod(proxy.sub(proxy.mulmod(left, right), parameter))
        if bit == "0":
            left = proxy.mod(proxy.sub(proxy.sqrmod(left), 2))
            right = cross
        else:
            right = proxy.mod(proxy.sub(proxy.sqrmod(right), 2))
            left = cross
    return left


def pplus1(proxy: ArithmeticProxy, params: dict) -> int | None:
    """Williams p+1 stage 1 using Lucas V and discriminant P²-4."""
    even = _even(proxy)
    if even:
        return _factor(proxy, even)
    if proxy.n <= 3:
        return None
    bound = _parameter(params, "B1", 2000, minimum=2)
    for attempt in range(_parameter(params, "retries", 8, maximum=50)):
        parameter = 3 if attempt == 0 else proxy.rng.randrange(3, max(4, proxy.n))
        g = proxy.gcd(proxy.sub(proxy.sqr(parameter), 4))
        if 1 < g < proxy.n:
            return _factor(proxy, g)
        if g == proxy.n:
            continue
        value = parameter
        for index, (prime, power) in enumerate(_prime_powers(bound)):
            value = _lucas_v(proxy, value, power)
            g = proxy.gcd(proxy.sub(value, 2))
            if index < 8 or index % 16 == 0 or g != 1:
                proxy.event("pplus_step", stage=1, B1=bound, prime=prime,
                            multiplier=power, P=str(parameter), value=str(value),
                            g=str(g), attempt=attempt + 1)
            if 1 < g < proxy.n:
                return _factor(proxy, g)
            if g == proxy.n:
                break
    return None


class _CurveFactor(Exception):
    def __init__(self, factor):
        self.factor = factor


class _CurveFailure(Exception):
    pass


def _ec_add(proxy, point, other, a):
    if point is None:
        return other
    if other is None:
        return point
    x1, y1 = point
    x2, y2 = other
    if x1 == x2:
        if proxy.mod(proxy.add(y1, y2)) == 0:
            return None
        if y1 != y2:
            # Equal x coordinates can represent different CRT signs over the
            # unknown prime fields. Their y difference reveals that mismatch.
            g = proxy.gcd(proxy.sub(y1, y2))
            if 1 < g < proxy.n:
                raise _CurveFactor(g)
            raise _CurveFailure()
        numerator = proxy.add(proxy.mul(3, proxy.sqr(x1)), a)
        denominator = proxy.mul(2, y1)
    else:
        numerator = proxy.sub(y2, y1)
        denominator = proxy.sub(x2, x1)
    g = proxy.gcd(denominator)
    if 1 < g < proxy.n:
        raise _CurveFactor(g)
    if g == proxy.n:
        raise _CurveFailure()
    slope = proxy.mulmod(numerator, proxy.inv(denominator))
    x3 = proxy.mod(proxy.sub(proxy.sub(proxy.sqrmod(slope), x1), x2))
    y3 = proxy.mod(proxy.sub(proxy.mulmod(slope, proxy.sub(x1, x3)), y1))
    return x3, y3


def _ec_mul(proxy, point, scalar, a):
    result = None
    for bit in bin(scalar)[2:]:
        proxy.check()
        result = _ec_add(proxy, result, result, a)
        if bit == "1":
            result = _ec_add(proxy, result, point, a)
    return result


def ecm(proxy: ArithmeticProxy, params: dict) -> int | None:
    """Lenstra ECM stage 1, affine points over Z/nZ.

    An uninvertible denominator reveals gcd(denominator,n). The unknown
    order of E(F_p) is never computed or invented.
    """
    even = _even(proxy)
    if even:
        return _factor(proxy, even)
    bound = _parameter(params, "B1", 300, minimum=2)
    curves = _parameter(params, "curves", 20, maximum=200)
    powers = list(_prime_powers(bound))
    for curve in range(1, curves + 1):
        proxy.check()
        x, y, a = (proxy.rng.randrange(1, proxy.n) for _ in range(3))
        b = proxy.mod(proxy.sub(proxy.sub(proxy.sqrmod(y), proxy.mulmod(proxy.sqrmod(x), x)), proxy.mulmod(a, x)))
        discriminant = proxy.add(proxy.mul(4, proxy.mul(proxy.sqr(a), a)), proxy.mul(27, proxy.sqr(b)))
        g = proxy.gcd(discriminant)
        proxy.event("curve_start", curve=curve, stage=1, B1=bound,
                    a=str(a), b=str(b), x=str(x), y=str(y),
                    order="unknown", discriminant_gcd=str(g))
        if 1 < g < proxy.n:
            proxy.event("curve_end", curve=curve, stage=1, B1=bound,
                        multiplier=0, outcome="factor_from_discriminant", factor=str(g))
            return _factor(proxy, g, curve=curve)
        if g == proxy.n:
            proxy.event("curve_end", curve=curve, stage=1, B1=bound,
                        multiplier=0, outcome="singular_curve")
            continue
        point = (x, y)
        try:
            for index, (prime, power) in enumerate(powers):
                point = _ec_mul(proxy, point, power, a)
                if index < 6 or index % 8 == 0 or point is None:
                    proxy.event("ecm_step", curve=curve, stage=1, B1=bound,
                                prime=prime, multiplier=power,
                                x=str(point[0]) if point else None,
                                y=str(point[1]) if point else None,
                                outcome="point" if point else "infinity")
                if point is None:
                    break
        except _CurveFactor as found:
            proxy.event("curve_end", curve=curve, stage=1, B1=bound,
                        multiplier=power, outcome="factor_from_denominator", factor=str(found.factor))
            return _factor(proxy, found.factor, curve=curve)
        except _CurveFailure:
            proxy.event("curve_end", curve=curve, stage=1, B1=bound,
                        multiplier=power, outcome="denominator_zero_mod_n")
            continue
        proxy.event("curve_end", curve=curve, stage=1, B1=bound,
                    multiplier=power if powers else 0,
                    outcome="infinity" if point is None else "stage1_exhausted")
    return None


def _tonelli_shanks(proxy, value, prime):
    """Square root modulo an odd prime, for the QS factor-base sieve."""
    value = proxy.mod(value, prime)
    if value == 0:
        return 0
    if prime == 2:
        return value
    if proxy.powmod(value, (prime - 1) // 2, prime) != 1:
        return None
    if prime % 4 == 3:
        return proxy.powmod(value, (prime + 1) // 4, prime)
    q, s = prime - 1, 0
    while q % 2 == 0:
        q //= 2
        s += 1
    nonresidue = 2
    while proxy.powmod(nonresidue, (prime - 1) // 2, prime) != prime - 1:
        nonresidue += 1
    c = proxy.powmod(nonresidue, q, prime)
    root = proxy.powmod(value, (q + 1) // 2, prime)
    residue = proxy.powmod(value, q, prime)
    m = s
    while residue != 1:
        i, square = 0, residue
        while square != 1 and i < m:
            square = proxy.sqrmod(square, prime)
            i += 1
        if i == m:
            return None
        b = proxy.powmod(c, 1 << (m - i - 1), prime)
        root = proxy.mulmod(root, b, prime)
        c = proxy.sqrmod(b, prime)
        residue = proxy.mulmod(residue, c, prime)
        m = i
    return root


def qs(proxy: ArithmeticProxy, params: dict) -> int | None:
    """Single-polynomial QS with exact prime-power sieving and GF(2) rows.

    Divide Q(x)=x²-n at its modular roots, retain B-smooth values, then find
    products of rows with even exponents. This modest implementation favors
    teaching-sized inputs and honestly stops on the common budget boundary.
    """
    even = _even(proxy)
    if even:
        return _factor(proxy, even)
    n = proxy.n
    root = proxy.isqrt(n)
    if proxy.sqr(root) == n:
        return _factor(proxy, root)
    bound = _parameter(params, "B", params.get("B1", 100), minimum=5, maximum=10000)
    interval = _parameter(params, "interval", 256, minimum=16, maximum=8192)
    blocks = _parameter(params, "blocks", 1000, maximum=10000)
    bases = []
    roots = {}
    for prime in primes_up_to(bound):
        if proxy.mod(n, prime) == 0:
            return _factor(proxy, prime)
        residue_root = _tonelli_shanks(proxy, n, prime)
        if residue_root is not None:
            roots[prime] = sorted({residue_root, (-residue_root) % prime})
            bases.append(prime)
    proxy.event("factor_base", B=bound, bases=bases, size=len(bases), method="single polynomial QS")
    if not bases:
        return None
    relations = []
    pivots = {}
    start = root + 1
    dependency_count = 0
    for block in range(blocks):
        proxy.check()
        xs = list(range(start, start + interval))
        remainders = [proxy.sub(proxy.sqr(x), n) for x in xs]
        exponents = [[0] * len(bases) for _ in xs]
        # Exact sieve at the roots x = ±sqrt(n) mod p. Both divisibility
        # checks and candidate integer divisions pass the arithmetic boundary.
        for column, prime in enumerate(bases):
            proxy.check()
            for residue_root in roots[prime]:
                offset = (residue_root - start) % prime
                for index in range(offset, interval, prime):
                    value = remainders[index]
                    while value > 1 and proxy.mod(value, prime) == 0:
                        value = proxy.floordiv(value, prime)
                        exponents[index][column] += 1
                    remainders[index] = value
        for index, remainder in enumerate(remainders):
            proxy.check()
            if remainder != 1:
                continue
            exps = exponents[index]
            parity = sum((exponent & 1) << column for column, exponent in enumerate(exps))
            row_number = len(relations)
            relations.append((xs[index], exps))
            relation_q = proxy.sub(proxy.sqr(xs[index]), n)
            relation_op_id = proxy.last_operation["op_id"]
            proxy.event("relation", row=row_number, x=str(xs[index]),
                        Q=str(relation_q), parity=str(parity),
                        bases=bases, exponents=exps)
            row, mask = parity, 1 << row_number
            while row:
                pivot = row.bit_length() - 1
                proxy.event("eliminate", row=row_number, parity=str(row), pivot=pivot, mask=str(mask),
                            relation_op_id=relation_op_id, bookkeeping="GF(2) bit masks; not a proxy integer arithmetic call")
                if pivot in pivots:
                    old_row, old_mask = pivots[pivot]
                    row ^= old_row
                    mask ^= old_mask
                else:
                    pivots[pivot] = row, mask
                    break
            if row:
                continue
            dependency_count += 1
            selected = [j for j in range(len(relations)) if mask >> j & 1]
            total_exponents = [0] * len(bases)
            X = 1
            for j in selected:
                X = proxy.mulmod(X, relations[j][0])
                for column, exponent in enumerate(relations[j][1]):
                    total_exponents[column] += exponent
            Y = 1
            for prime, exponent in zip(bases, total_exponents):
                if exponent:
                    Y = proxy.mulmod(Y, proxy.powmod(prime, exponent // 2))
            proxy.event("dependency", rows=selected, mask=str(mask), X=str(X), Y=str(Y),
                        congruence=proxy.sqrmod(X) == proxy.sqrmod(Y))
            for candidate in (proxy.gcd(abs(proxy.sub(X, Y))), proxy.gcd(proxy.add(X, Y))):
                if 1 < candidate < n:
                    return _factor(proxy, candidate)
        if block < 4 or block % 8 == 0:
            proxy.event("sieve_block", block=block, start=str(start), interval=interval,
                        relations=len(relations), rank=len(pivots), dependencies=dependency_count)
        start += interval
    return None


ALGORITHMS = {
    "trial": {"name": "试除法", "description": "从小因子逐一试除，适合包含很小素因子的整数。", "func": trial},
    "fermat": {"name": "Fermat 平方差法", "description": "搜索 n=a²-b²，适合两个素因子非常接近的情况。", "func": fermat},
    "rho": {"name": "Pollard ρ", "description": "随机迭代与最大公约数，默认使用 Brent 批量 GCD。", "func": rho},
    "pminus1": {"name": "Pollard p−1", "description": "第一阶段：利用素因子 p 的 p−1 光滑性。", "func": pminus1},
    "pplus1": {"name": "Williams p+1", "description": "第一阶段：Lucas V 序列，利用 p+1 光滑性。", "func": pplus1},
    "ecm": {"name": "椭圆曲线法 ECM", "description": "仿射坐标第一阶段，通过不可逆分母的 GCD 寻找因子。", "func": ecm},
    "qs": {"name": "二次筛 QS", "description": "单多项式精确筛、光滑关系与 GF(2) 消元，适合教学规模。", "func": qs},
}
