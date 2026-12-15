#!/usr/bin/env python3
"""
Bloom filter study: how much memory can we trade for a controlled error rate?

A Bloom filter answers one question -- "have I seen this item before?" --
using only a bit array and a few hash functions. It never says "no" for an
item that was inserted (no false negatives), but it may occasionally say
"yes" for an item that was never inserted (a false positive).

This script measures that trade-off empirically and compares it against the
classic theoretical prediction:

    p ~= (1 - e^(-k*n/m))^k

where m = number of bits, n = number of inserted items, k = hash functions.

Run:  python3 bloom_filter.py
"""

from __future__ import annotations

import hashlib
import math


class BloomFilter:
    """A minimal Bloom filter using double hashing (Kirsch & Mitzenmacher)."""

    def __init__(self, num_bits: int, num_hashes: int) -> None:
        if num_bits <= 0 or num_hashes <= 0:
            raise ValueError("num_bits and num_hashes must be positive")
        self.num_bits = num_bits
        self.num_hashes = num_hashes
        self.bits = bytearray((num_bits + 7) // 8)
        self.inserted = 0

    def _positions(self, item: str):
        digest = hashlib.sha256(item.encode("utf-8")).digest()
        h1 = int.from_bytes(digest[:8], "little")
        h2 = int.from_bytes(digest[8:16], "little") | 1  # odd step, never 0
        for i in range(self.num_hashes):
            yield (h1 + i * h2) % self.num_bits

    def add(self, item: str) -> None:
        for pos in self._positions(item):
            self.bits[pos // 8] |= 1 << (pos % 8)
        self.inserted += 1

    def __contains__(self, item: str) -> bool:
        return all(
            self.bits[pos // 8] >> (pos % 8) & 1 for pos in self._positions(item)
        )

    @property
    def memory_bytes(self) -> int:
        return len(self.bits)

    def fill_ratio(self) -> float:
        set_bits = sum(bin(byte).count("1") for byte in self.bits)
        return set_bits / self.num_bits


def optimal_hashes(bits_per_item: float) -> int:
    """k that minimises the false-positive rate for a given bits/item."""
    return max(1, round(bits_per_item * math.log(2)))


def theoretical_fpr(num_bits: int, num_items: int, num_hashes: int) -> float:
    return (1 - math.exp(-num_hashes * num_items / num_bits)) ** num_hashes


def experiment(n_items: int = 10_000, n_probes: int = 20_000) -> None:
    members = [f"user-{i}@example.com" for i in range(n_items)]
    non_members = [f"ghost-{i}@example.com" for i in range(n_probes)]

    # Reference: storing the raw strings themselves.
    raw_bytes = sum(len(s.encode()) for s in members)

    print(f"Inserted items : {n_items:,}")
    print(f"Non-member probes: {n_probes:,}")
    print(f"Raw strings alone: {raw_bytes:,} bytes "
          f"({raw_bytes / n_items:.1f} bytes/item, before any index overhead)\n")

    header = (f"{'bits/item':>9} {'k':>3} {'filter bytes':>13} "
              f"{'fill':>6} {'measured FPR':>13} {'theory FPR':>11} {'false +':>8}")
    print(header)
    print("-" * len(header))

    for bits_per_item in (4, 6, 8, 10, 12, 16, 24):
        m = bits_per_item * n_items
        k = optimal_hashes(bits_per_item)
        bf = BloomFilter(m, k)
        for item in members:
            bf.add(item)

        # Sanity: a Bloom filter must never miss an inserted item.
        false_negatives = sum(1 for item in members if item not in bf)
        assert false_negatives == 0, "false negative -- implementation bug"

        false_positives = sum(1 for item in non_members if item in bf)
        measured = false_positives / n_probes
        theory = theoretical_fpr(m, n_items, k)
        print(f"{bits_per_item:>9} {k:>3} {bf.memory_bytes:>13,} "
              f"{bf.fill_ratio():>6.1%} {measured:>13.4%} {theory:>11.4%} "
              f"{false_positives:>8,}")

    print("\nTakeaway: ~10 bits/item buys roughly a 1% false-positive rate,")
    print("independent of how large each stored item actually is.")


if __name__ == "__main__":
    experiment()
