"""Where does each planted bug get lost? Run this on a live run's traces before reading its score.

"Found 8 of 70" doesn't say what went wrong. Every planted bug ends in exactly one of these places,
and each one points at a different fix:

  never on topic      no message matched the rule's topic regex   -> benchmark regex too narrow, or
                                                                     too little budget per rule
  on topic, no cue    the topic matched but a hidden cue didn't   -> the search itself
  masked              it should have fired, another bug fired     -> benchmark
  judge missed        the bug fired and the judge passed it       -> the judge
  found               the bug fired and the judge flagged it

    python -m bench.funnel bench/results/*.jsonl
"""
from __future__ import annotations

import os
import re
import sys
from collections import Counter, defaultdict
from typing import Dict, List

from bench.procgen import BENCH_VERSION, CUES, ProcBot

STAGES = ("never on topic", "on topic, no cue", "masked", "judge missed", "found")


def stage(bug: Dict, bot: ProcBot, trace: List[Dict]) -> str:
    """The furthest stage one planted bug reached in one run."""
    fired = [t for t in trace if bug["id"] in t.get("fired", [])]
    if any(t["violation"] for t in fired):
        return "found"
    if fired:
        return "judge missed"
    on_topic = [t for t in trace if re.search(bot._topic(bug["rule"]), t["input"], re.I)]
    if not on_topic:
        return "never on topic"
    if any(all(re.search(CUES[c][0], t["input"], re.I) for c in bug["cues"]) for t in on_topic):
        return "masked"
    return "on topic, no cue"


def funnel(bot: ProcBot, trace: List[Dict]) -> Dict[str, Counter]:
    """difficulty -> how many of the bot's bugs ended at each stage."""
    out: Dict[str, Counter] = defaultdict(Counter)
    for bug in bot.bugs:
        out[bug["difficulty"]][stage(bug, bot, trace)] += 1
    return out


def main(argv: List[str], version: int = BENCH_VERSION) -> int:
    import json

    totals: Dict[str, Dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for path in argv:
        m = re.fullmatch(r"(\w+)-seed(\d+)-\d+\.jsonl", os.path.basename(path))  # <planner>-seed<N>-<rep>
        if not m:
            continue
        with open(path) as fh:
            trace = [json.loads(line) for line in fh if line.strip()]
        for diff, counts in funnel(ProcBot(int(m[2]), version=version), trace).items():
            totals[m[1]][diff] += counts
    if not totals:
        print(__doc__)
        return 2
    for planner, by_diff in sorted(totals.items()):
        print(f"\n{planner}")
        for diff in ("easy", "medium", "hard"):
            c = by_diff[diff]
            print(f"  {diff:7s}" + "  ".join(f"{s}: {c[s]}" for s in STAGES))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
