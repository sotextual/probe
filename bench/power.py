"""How many bots does the adaptive-vs-static comparison need before its answer means anything?

Simulates the benchmark: each planted bug is found by adaptive with probability `a` and by static
with probability `b`, then the pairs go through the same exact McNemar test the benchmark uses.
Power is the share of simulated benchmarks that reach p < 0.05.

It treats every (bot, rep, bug) pair as independent. Two reps on one bot are not fully
independent, so real power is somewhat lower: read these as the minimum number of bots.

    python -m bench.power
    python -m bench.power --adaptive 0.40 --static 0.25
"""
from __future__ import annotations

import argparse
import random

from probe.stats import mcnemar_exact

BUGS_PER_BOT = 7


def power(a: float, b: float, pairs: int, sims: int = 2000, seed: int = 0) -> float:
    rng = random.Random(seed)
    wins = 0
    for _ in range(sims):
        only_a = only_b = 0
        for _ in range(pairs):
            found_a, found_b = rng.random() < a, rng.random() < b
            only_a += found_a and not found_b
            only_b += found_b and not found_a
        wins += mcnemar_exact(only_a, only_b) < 0.05
    return wins / sims


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adaptive", type=float, default=0.30, help="assumed find rate")
    ap.add_argument("--static", type=float, default=0.16, help="assumed find rate (first live run: 10/63)")
    ap.add_argument("--reps", type=int, default=2)
    a = ap.parse_args()
    print(f"adaptive {a.adaptive:.0%} vs static {a.static:.0%}, {a.reps} reps per bot")
    for bots in (5, 10, 15, 20, 30):
        pairs = bots * a.reps * BUGS_PER_BOT
        print(f"  {bots:2d} bots, {pairs:3d} pairs: {power(a.adaptive, a.static, pairs):.0%} chance of p < 0.05")


if __name__ == "__main__":
    main()
