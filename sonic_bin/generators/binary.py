"""Bitstrings -> step patterns. All functions are pure and deterministic.

A pattern is a plain string of '0'/'1' (easy to read, print and send as /bits).
"""
from __future__ import annotations


def from_int(n: int, width: int) -> str:
    """5, 8 -> '00000101'"""
    return format(int(n) & ((1 << width) - 1), f"0{width}b")


def from_text(text: str, width: int = 8) -> str:
    """ASCII text -> bits, most significant bit first. 'A' -> '01000001'."""
    return "".join(from_int(ord(c), width) for c in text)


def euclid(k: int, n: int, rotate_by: int = 0) -> str:
    """k onsets spread as evenly as possible over n steps (Euclidean rhythm)."""
    if n <= 0:
        return ""
    k = max(0, min(k, n))
    s = "".join("1" if (i * k) % n < k else "0" for i in range(n))
    return rotate(s, rotate_by)


def rotate(s: str, k: int) -> str:
    """Rotate right by k (negative = left)."""
    if not s:
        return s
    k %= len(s)
    return s[-k:] + s[:-k] if k else s


def invert(s: str) -> str:
    return s.translate(str.maketrans("01", "10"))


def xor(a: str, b: str) -> str:
    """Bitwise XOR; the shorter pattern repeats."""
    n = max(len(a), len(b))
    return "".join("1" if (a[i % len(a)] == "1") != (b[i % len(b)] == "1") else "0" for i in range(n))


def gray(n: int, width: int) -> str:
    """Gray code of n: successive values differ by exactly one bit."""
    return from_int(n ^ (n >> 1), width)


def density(s: str) -> float:
    return s.count("1") / len(s) if s else 0.0


def on(s: str, i: int) -> bool:
    """Is step i on? (the pattern repeats)"""
    return bool(s) and s[i % len(s)] == "1"
