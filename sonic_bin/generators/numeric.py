"""Numbers as score: primes, digits of pi, Fibonacci, elementary cellular automata.
Everything is exact integer maths and computed once (call these from setup())."""
from __future__ import annotations

import functools

import numpy as np


def primes_below(n: int) -> list[int]:
    if n < 3:
        return [2] if n > 2 else []
    sieve = np.ones(n, dtype=bool)
    sieve[:2] = False
    for i in range(2, int(n ** 0.5) + 1):
        if sieve[i]:
            sieve[i * i::i] = False
    return np.flatnonzero(sieve).tolist()


def primes(count: int) -> list[int]:
    """The first `count` primes."""
    limit = max(16, int(count * (np.log(count + 2) + np.log(np.log(count + 2)) + 2)))
    p = primes_below(limit)
    while len(p) < count:
        limit *= 2
        p = primes_below(limit)
    return p[:count]


def is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    i = 3
    while i * i <= n:
        if n % i == 0:
            return False
        i += 2
    return True


def prime_gaps(count: int) -> list[int]:
    p = primes(count + 1)
    return [b - a for a, b in zip(p, p[1:])]


@functools.lru_cache(maxsize=8)
def _pi_string(n: int) -> str:
    # Machin's formula with integer fixed point: pi = 16 atan(1/5) - 4 atan(1/239)
    scale = 10 ** (n + 10)

    def arctan_inv(x):
        total = term = scale // x
        x2, k, sign = x * x, 1, -1
        while term:
            term //= x2
            k += 2
            total += sign * (term // k)
            sign = -sign
        return total

    return str(16 * arctan_inv(5) - 4 * arctan_inv(239))[:n]


def pi_digits(n: int) -> list[int]:
    """First n decimal digits of pi: [3, 1, 4, 1, 5, 9, ...]"""
    return [int(c) for c in _pi_string(int(n))]


def fibonacci(n: int) -> list[int]:
    out, a, b = [], 0, 1
    for _ in range(n):
        out.append(a)
        a, b = b, a + b
    return out


def automaton(rule: int, width: int, generations: int, init: np.ndarray | None = None) -> np.ndarray:
    """Elementary cellular automaton (Wolfram rule 0-255) on a ring.
    Returns (generations, width) of 0/1. Default start: one live cell in the middle."""
    table = np.array([(rule >> i) & 1 for i in range(8)], dtype=np.uint8)
    row = np.zeros(width, np.uint8)
    if init is None:
        row[width // 2] = 1
    else:
        row[:] = np.asarray(init, np.uint8)[:width]
    out = np.zeros((generations, width), np.uint8)
    for g in range(generations):
        out[g] = row
        idx = (np.roll(row, 1) << 2) | (row << 1) | np.roll(row, -1)
        row = table[idx]
    return out


def row_bits(row) -> str:
    return "".join("1" if x else "0" for x in row)
