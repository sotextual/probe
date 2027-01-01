"""Reconstruct the discovery estimates and the paired bootstrap."""
import gzip
import json
import math
import random
import statistics
from pathlib import Path


def discovery(c, k, calls):
    p = math.comb(k, c) / math.comb(16, c) / 7
    return 1 - (1 - p) ** calls


def expected(k, calls):
    return sum(count * discovery(c, k, calls) for c, count in enumerate((2, 3, 2)))


with gzip.open(Path(__file__).with_name("results.json.gz")) as report:
    methods = json.load(report)["methods"]

means = {}
for k in range(4):
    method = methods[f"fuzz-k{k}"]
    runs = method["runs"]
    bots = sorted({r["bot"] for r in runs})
    assert len(bots) == 20 and len(runs) == 1000
    means[k] = {b: statistics.mean(r["n_found"] for r in runs if r["bot"] == b) for b in bots}
    counts = method["summary"]["by_difficulty"]
    print(k, "observed", statistics.mean(means[k].values()), "by difficulty",
          [counts[c]["found"] for c in ("easy", "medium", "hard")])
    print("Expected at 60 calls and 240 phrases", expected(k, 60), expected(k, 240 // (1 + k)))

for k in (2, 3):
    p = math.comb(k, 2) / 840
    print(k, "pair discovery", discovery(2, k, 60), "calls for 50% and 90%",
          [math.ceil(math.log1p(-q) / math.log1p(-p)) for q in (0.5, 0.9)])

assert means[3].keys() == means[2].keys()
diff = [means[3][bot] - means[2][bot] for bot in means[2]]
rng = random.Random(2027)
samples = sorted(statistics.mean(rng.choices(diff, k=20)) for _ in range(10000))
print("Mean gain and 95% interval", statistics.mean(diff), samples[249], samples[9749])
assert [round(x, 3) for x in (statistics.mean(diff), samples[249], samples[9749])] == [0.679, 0.619, 0.739]
