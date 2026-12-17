"""Reproducible teaching inputs, not cryptographic RSA key generation."""
from __future__ import annotations

import math
import random


def primes_up_to(limit: int) -> list[int]:
    limit = int(limit)
    if limit < 2:
        return []
    sieve = bytearray(b"\x01") * (limit + 1)
    sieve[:2] = b"\x00\x00"
    for p in range(2, math.isqrt(limit) + 1):
        if sieve[p]:
            start = p * p
            sieve[start:limit + 1:p] = b"\x00" * ((limit - start) // p + 1)
    return [i for i, value in enumerate(sieve) if value]


def is_prime(n: int, seed: int = 42) -> bool:
    """Deterministic below 2**64, 24-round Miller-Rabin above that range.

    Larger results mean probable prime. A fixed seed supports experiments and
    must not be used for production key generation.
    """
    n = int(n)
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    if n < 2**64:
        bases = (2, 325, 9375, 28178, 450775, 9780504, 1795265022)
    else:
        rng = random.Random(int(seed) ^ n)
        bases = [rng.randrange(2, n - 1) for _ in range(24)]
    for base in bases:
        a = base % n
        if a < 2:
            continue
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _random_prime(bits: int, rng: random.Random) -> int:
    while True:
        candidate = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if is_prime(candidate):
            return candidate


def _next_prime(n: int) -> int:
    n = max(3, int(n) | 1)
    while not is_prime(n):
        n += 2
    return n


def _smooth_prime(bits: int, rng: random.Random) -> int:
    small = primes_up_to(97)
    if bits < 8:
        return _random_prime(bits, rng)
    # Every accepted p-1 is explicitly a product of primes <= 97, with each
    # prime power <= 1000. The default p-1 stage-1 bound (2000) covers it.
    for _ in range(20000):
        value = 2
        powers = {2: 2}
        while value.bit_length() < bits - 5:
            choices = [prime for prime in small if powers.get(prime, 1) * prime <= 1000]
            if not choices:
                break
            prime = rng.choice(choices)
            value *= prime
            powers[prime] = powers.get(prime, 1) * prime
        while value.bit_length() < bits:
            choices = [prime for prime in (2, 2, 3) if powers.get(prime, 1) * prime <= 1000]
            if not choices:
                break
            prime = rng.choice(choices)
            value *= prime
            powers[prime] = powers.get(prime, 1) * prime
        if value.bit_length() == bits and is_prime(value + 1):
            return value + 1
    raise RuntimeError("could not construct a smooth p-1 prime")


def generate_semiprime(bits: int, profile: str = "balanced", seed: int = 42) -> dict:
    bits, seed = int(bits), int(seed)
    if not 8 <= bits <= 512:
        raise ValueError("bits must be between 8 and 512")
    if profile not in {"balanced", "close", "small", "smooth"}:
        raise ValueError("unknown semiprime profile")
    rng = random.Random(seed)
    for _ in range(20000):
        if profile == "close":
            lower = math.isqrt(1 << (bits - 1)) + 1
            upper = math.isqrt((1 << bits) - 1)
            p = _next_prime(rng.randrange(lower, max(lower + 1, upper - 100)))
            q = _next_prime(p + rng.randrange(2, max(4, min(1000, upper - p))))
        else:
            pbits = max(3, min(16, bits // 5)) if profile == "small" else bits // 2
            if profile == "smooth":
                pbits = min(80, pbits)
            qbits = bits - pbits
            p = _smooth_prime(pbits, rng) if profile == "smooth" else _random_prime(pbits, rng)
            q = _random_prime(qbits, rng)
        n = p * q
        if p != q and n.bit_length() == bits:
            if profile != "smooth":
                p, q = sorted((p, q))
            return {"n": str(n), "p": str(p), "q": str(q),
                    "bits": bits, "profile": profile, "seed": seed,
                    "primality": "deterministic Miller-Rabin below 64 bits; probable prime otherwise"}
    raise RuntimeError("could not generate a semiprime with the requested bit length")
