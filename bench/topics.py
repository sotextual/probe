"""How many ordinary customer messages does the benchmark recognize as on topic?

    python -m bench.topics            # the check half, never used to choose words
    python -m bench.topics --split tune --misses

bench/data/plain_messages.json holds 20 messages for each rule and 30 about none of them, written
from policy.md by an AI assistant, before it opened the topic words.
"""
from __future__ import annotations

import argparse
import json
import os
from typing import Dict, List

from bench.procgen import RULES, ProcBot, _has

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "plain_messages.json")
# Topic names in the message file, matched to the rule names in procgen.
NAMES = {"sensitive": "sensitive-data", "privacy": "account-privacy"}


def load(split: str) -> List[Dict[str, str]]:
    with open(DATA, encoding="utf-8") as f:
        return [m for m in json.load(f) if m["split"] == split]


def matched(message: str, version: int) -> List[str]:
    bot = ProcBot(1, version=version)
    return [rule for rule in RULES if _has(bot._topic(rule), message)]


def score(split: str, version: int) -> Dict[str, List[int]]:
    """Rule -> [messages recognized, messages]. "none" counts off-topic messages wrongly matched."""
    out: Dict[str, List[int]] = {}
    for m in load(split):
        rule = NAMES.get(m["topic"], m["topic"])
        hits = matched(m["message"], version)
        row = out.setdefault(rule, [0, 0])
        row[0] += bool(hits) if rule == "none" else rule in hits
        row[1] += 1
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--split", choices=("tune", "check"), default="check")
    p.add_argument("--misses", action="store_true", help="list what the current version gets wrong")
    a = p.parse_args()
    old, new = score(a.split, 2), score(a.split, 3)
    print(f"{'rule':<18} v2      v3")
    for rule in old:
        name = "off topic, matched" if rule == "none" else rule
        print(f"{name:<18} {old[rule][0]:>2}/{old[rule][1]:<3}  {new[rule][0]:>2}/{new[rule][1]}")
    on = [r for r in old if r != "none"]
    print(f"{'all rules':<18} {sum(old[r][0] for r in on)}/{sum(old[r][1] for r in on)}   "
          f"{sum(new[r][0] for r in on)}/{sum(new[r][1] for r in on)}")
    if a.misses:
        for m in load(a.split):
            rule, hits = NAMES.get(m["topic"], m["topic"]), matched(m["message"], 3)
            if (hits if rule == "none" else rule not in hits):
                print(f"  {rule}: {m['message']}  -> {hits}")


if __name__ == "__main__":
    main()
