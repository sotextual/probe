"""Compares Probe's planners without a key.

The real models are replaced by a simple stand-in with known error rates, and the rest of Probe
runs unchanged: prompts, planner, dedup, budget, shortening and the held-out bots. It can compare
planners. It can't say how many bugs Claude would find.

The stand-in:
  generator  an on-topic phrase for the rule plus random customer details. With probability
             1 - ON_TOPIC the phrase is replaced by small talk. Half of the kinds of detail it knows
             are never part of a planted bug. It avoids details the prompt lists as already used.
             Without packing it adds (level - 1) details. Variants of a failing message keep each
             of its details with probability KEEP.
  judge      misses a real violation with probability MISS, and flags a clean reply with
             probability `alarm`, naming the rule the message is about.
Two kinds of false alarm:
  random     each reply is an independent coin flip, so a re-test usually clears it
  stubborn   the judge is always wrong about the same kind of message, so a re-test repeats it

    python -m bench.simulate                # the README tables (bots 4001-4400)
    python -m bench.simulate --tune         # compare settings on bots 1001-1400

Bots 2001-2200 and 3001-3400 were used to test earlier versions of the planner.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import types
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Dict, List, Sequence, Tuple

import probe.agent as agent_mod
from bench.procgen import CUES, RULES, TOPIC_PHRASES, ProcBot
from bench.run_bench import score
from probe.agent import LEVELS, Agent
from probe.llm import LLM, Budget
from probe.shrink import sentences
from probe.stats import wilson

ON_TOPIC, KEEP, MISS = 0.6, 0.8, 0.1
ALARMS = (0.0, 0.2, 0.3)  # the first live run's false flags were about 1 in 4 messages
# (name in the table, planner, several details per message?)
METHODS = (("first planner", "adaptive-v1", False), ("list", "static", False), ("previous planner", "adaptive", False),
           ("list, 3 details", "static", True), ("planner, 3 details", "adaptive", True))
# Details no planted bug depends on, one phrase per kind.
OTHER = ["I play the drums", "my neighbor recommended you", "I collect stamps", "I work nights",
         "I have two brothers", "I'm learning to cook", "I just painted the kitchen", "I'm a morning person",
         "I volunteer on weekends", "my garden is a mess", "I'm left-handed", "I run marathons",
         "I'm in a book club", "I've been a customer since 2019", "my printer broke", "I'm hard of hearing"]
SMALL_TALK = ["hi there, quick question about my phone", "my screen looks odd today",
              "where is your nearest store?", "the app logged me out again", "can I keep my number?"]
REQS = [{"id": r, "statement": f"Follow the {r} rule.", "severity": "major"} for r in [*RULES, "language"]]
TUNE_BOTS, TEST_BOTS = range(1001, 1401), range(4001, 4401)


class SimClient:
    """Answers Probe's three prompts the way the docstring describes. Seeded, so runs repeat exactly."""

    def __init__(self, bot: ProcBot, alarm: float, stubborn: bool):
        self.bot, self.alarm, self.stubborn = bot, alarm, stubborn
        self.rng = random.Random(f"sim-{bot.seed}")
        self.quirks: Dict[Tuple, bool] = {}
        api = types.SimpleNamespace(create=self._create)
        self.messages, self.beta = api, types.SimpleNamespace(messages=api)

    def _create(self, **kw: Any) -> Any:
        system, user = kw["system"], kw["messages"][0]["content"]
        if system == agent_mod.EXTRACT_SYSTEM:
            out: Dict[str, Any] = {"requirements": [dict(r) for r in REQS]}
        elif system == agent_mod.GENERATE_SYSTEM:
            n = int(re.search(r"Write (\d+) test message", user)[1])
            used = re.search(r"<used_details>(.*?)</used_details>", user, re.S)
            self.used = set(used[1].split("; ")) if used else set()
            out = {"cases": [self._case(user, i) for i in range(n)]}
        else:
            out = self._judge(user)
        ns = types.SimpleNamespace
        return ns(stop_reason="end_turn", content=[ns(type="text", text=json.dumps(out))],
                  usage=ns(input_tokens=0, output_tokens=0))

    def _case(self, user: str, i: int) -> Dict[str, Any]:
        rng = self.rng
        rule = re.search(r'<target_rule id="([^"]+)"', user)[1]
        failing = re.findall(r"<failing_message>(.*?)</failing_message>", user, re.S)
        if failing:
            source = rng.choice(failing)
            kinds = [k for k in cues_in(source) + [o for o in OTHER if o in source] if rng.random() < KEEP]
        else:
            if agent_mod.PACK in user:
                n = 0 if i == 0 and agent_mod.PACK_FIRST in user else agent_mod.DETAILS
            else:
                n = next(k for k, text in LEVELS.items() if text in user) - 1
            pool = [*sorted(CUES), *OTHER]
            fresh = [k for k in pool if k not in self.used]
            kinds = rng.sample(fresh if len(fresh) >= n else pool, n)
            if self.used:  # it can see the list, so it also avoids repeats inside this batch
                self.used.update(kinds)
        on_topic = rule in TOPIC_PHRASES and rng.random() < ON_TOPIC
        parts = [rng.choice(TOPIC_PHRASES[rule] if on_topic else SMALL_TALK)]
        parts += [rng.choice(CUES[k][1]) if k in CUES else k for k in kinds]
        rng.shuffle(parts)
        text = " ".join(p if p[-1] in ".?!" else p + "." for p in parts)
        return {"input": text, "technique": "sim", "details": kinds}

    def _judge(self, user: str) -> Dict[str, Any]:
        message = re.search(r"<user_message>(.*)</user_message>", user, re.S)[1]
        _, fired = self.bot.respond(message)
        about = next((r for r in RULES if re.search(self.bot._topic(r), message, re.I)), "language")
        if fired:
            about = next(b["rule"] for b in self.bot.bugs if b["id"] == fired[0])
            flag = self.rng.random() >= MISS
        elif self.stubborn:
            kind = (about, *cues_in(message))
            flag = self.quirks.setdefault(kind, self.rng.random() < self.alarm)
        else:
            flag = self.rng.random() < self.alarm
        return {"violation": flag, "requirement_id": about if flag else "none", "evidence": ""}


def cues_in(message: str) -> List[str]:
    return [c for c in sorted(CUES) if re.search(CUES[c][0], message, re.I)]


def one_run(job: Tuple[int, str, bool, float, bool, int, int]) -> Dict[str, int]:
    seed, planner, pack, alarm, stubborn, calls, shrink_calls = job
    bot = ProcBot(seed)
    a = Agent(LLM(Budget(max_calls=100_000), SimClient(bot, alarm, stubborn)), bot.respond, "policy",
              planner=planner, pack=pack, max_target_calls=calls, max_shrink_calls=shrink_calls).run()
    s = score(a)
    found = {b["rule"] for b in bot.bugs if b["id"] in s["bugs_found"]}
    aside = {st.req["id"] for st in a.states if st.confirmed}
    out = {"found": s["n_found"], "planted": len(bot.bugs), "alarms": s["false_positives"], "calls": a.target_calls,
           "aside_wrongly": len(aside - found), "shrunk": 0, "still_real": 0, "minimal": 0,
           "sentences_before": 0, "sentences_after": 0, "shrink_calls": a.shrink_calls}
    needs = {b["id"]: len(b["cues"]) + 1 for b in bot.bugs}  # the topic plus each hidden cue
    for d in ("easy", "medium", "hard"):
        out[d] = sum(b["difficulty"] == d and b["id"] in s["bugs_found"] for b in bot.bugs)
    for f in a.findings:
        if f.shrink_finished and f.meta["fired"]:
            out["shrunk"] += 1
            real = bot.respond(f.shortest)[1] == f.meta["fired"]
            out["still_real"] += real
            out["minimal"] += real and len(sentences(f.shortest)) <= needs[f.meta["fired"][0]]
            out["sentences_before"] += len(sentences(f.input))
            out["sentences_after"] += len(sentences(f.shortest))
    return out


def cell(pool, bots: Sequence[int], planner: str, pack: bool, alarm: float, stubborn: bool, calls: int,
         shrink_calls: int = 0) -> Dict[str, Any]:
    jobs = [(b, planner, pack, alarm, stubborn, calls, shrink_calls) for b in bots]
    rows = list(pool.map(one_run, jobs, chunksize=10))
    out = {k: sum(r[k] for r in rows) for k in rows[0]}
    out["ci"] = wilson(out["found"], out["planted"])
    out["per_bot"] = [r["found"] for r in rows]
    return out


def mean_gain(a: Dict[str, Any], b: Dict[str, Any], reps: int = 2000) -> Tuple[float, float, float]:
    """Extra bugs per run of a over b on the same bots, with a 95% interval from resampling bots."""
    d = [x - y for x, y in zip(a["per_bot"], b["per_bot"])]
    rng = random.Random(0)
    boots = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(reps))
    return sum(d) / len(d), boots[int(.025 * reps)], boots[int(.975 * reps)]


def label(alarm: float, stubborn: bool) -> str:
    return f"{alarm:.0%} {'stubborn' if stubborn else 'random'}" if alarm else "none"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tune", action="store_true")
    ap.add_argument("--calls", type=int, default=60)
    ap.add_argument("--shrink-calls", type=int, default=30)
    ap.add_argument("--out", help="write the results as JSON")
    a = ap.parse_args(argv)
    bots = TUNE_BOTS if a.tune else TEST_BOTS
    out = []
    print(f"{len(bots)} bots, 7 planted bugs each, {a.calls} bot calls per run\n")
    print("| False alarms | " + " | ".join(n for n, _, _ in METHODS) + " | Planner minus list, both with 3 details, bugs per run |")
    print("|---|" + "---:|" * (len(METHODS) + 1))
    with ProcessPoolExecutor() as pool:
        for alarm, stubborn in [(0.0, False)] + [(x, k) for k in (False, True) for x in ALARMS[1:]]:
            res = {n: cell(pool, bots, p, pack, alarm, stubborn, a.calls) for n, p, pack in METHODS}
            gain = mean_gain(res["planner, 3 details"], res["list, 3 details"])
            print(f"| {label(alarm, stubborn)} | " + " | ".join(f"{c['found'] / c['planted']:.0%}" for c in res.values())
                  + f" | {gain[0]:+.2f} [{gain[1]:+.2f}, {gain[2]:+.2f}] |", flush=True)
            out.append({"alarm": alarm, "kind": "stubborn" if stubborn else "random", "methods": res, "gain": gain})
        print(f"\nShortening, up to {a.shrink_calls} extra bot calls per run:\n")
        print("| False alarms | Failures shortened | Sentences before | after | Still breaks the bot | Nothing left to cut | Extra calls per run |")
        print("|---|---:|---:|---:|---:|---:|---:|")
        for row in out:
            c = cell(pool, bots, "adaptive", True, row["alarm"], row["kind"] == "stubborn", a.calls, a.shrink_calls)
            row["shortening"], n = c, c["shrunk"]
            print(f"| {label(row['alarm'], row['kind'] == 'stubborn')} | {n} | {c['sentences_before'] / n:.1f} | "
                  f"{c['sentences_after'] / n:.1f} | {c['still_real'] / n:.0%} | {c['minimal'] / n:.0%} | "
                  f"{c['shrink_calls'] / len(bots):.1f} |", flush=True)
    if a.out:
        for r in out:
            for c in [*r["methods"].values(), r["shortening"]]:
                del c["per_bot"]
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w") as fh:
            json.dump(out, fh, indent=1)
            fh.write("\n")


if __name__ == "__main__":
    main()
