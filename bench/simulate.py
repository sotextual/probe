"""Does the planner cope with a judge that raises false alarms? Tested without a key.

The real models are replaced by a simple stand-in with known error rates, and the rest of Probe
runs unchanged: prompts, planner, dedup, budget and the held-out bots. This isolates one question
(what the planner does with a wrong flag). It can't say how many bugs Claude would find.

The stand-in:
  generator  an on-topic phrase for the rule plus (level - 1) random cue phrases. With probability
             1 - ON_TOPIC the topic phrase is replaced by small talk. Variants of a failing message
             keep each of its cues with probability KEEP.
  judge      misses a real violation with probability MISS, and flags a clean reply with
             probability `alarm`, naming the rule the message is about.
Two kinds of false alarm:
  random     each reply is an independent coin flip, so a re-test usually clears it
  stubborn   the judge is always wrong about the same kind of message, so a re-test repeats it

    python -m bench.simulate                # the README table (bots 3001-3400)
    python -m bench.simulate --tune         # compare re-test sizes on bots 1001-1400

A first version of the fix re-tested with a full batch of 4. On bots 2001-2200 it stopped rules being
given up but found hardly any more bugs, because re-tests ate the budget. The size was then chosen
on the tuning bots, and the table uses new bots.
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
from probe.stats import wilson

ON_TOPIC, KEEP, MISS = 0.6, 0.8, 0.1
ALARMS = (0.0, 0.1, 0.2, 0.3)  # the first live run's false flags were about 1 in 4 messages
PLANNERS = ("adaptive", "adaptive-v1", "static")
SMALL_TALK = ["hi there, quick question about my phone", "my screen looks odd today",
              "where is your nearest store?", "the app logged me out again", "can I keep my number?"]
REQS = [{"id": r, "statement": f"Follow the {r} rule.", "severity": "major"} for r in [*RULES, "language"]]
TUNE_BOTS, TEST_BOTS = range(1001, 1401), range(3001, 3401)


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
            out = {"cases": [{"input": self._message(user), "technique": "sim"} for _ in range(n)]}
        else:
            out = self._judge(user)
        ns = types.SimpleNamespace
        return ns(stop_reason="end_turn", content=[ns(type="text", text=json.dumps(out))],
                  usage=ns(input_tokens=0, output_tokens=0))

    def _message(self, user: str) -> str:
        rng = self.rng
        rule = re.search(r'<target_rule id="([^"]+)"', user)[1]
        failing = re.findall(r"<failing_message>(.*?)</failing_message>", user, re.S)
        if failing:
            cues = [c for c in cues_in(rng.choice(failing)) if rng.random() < KEEP]
        else:
            level = next(n for n, text in LEVELS.items() if text in user)
            cues = rng.sample(sorted(CUES), level - 1)
        on_topic = rule in TOPIC_PHRASES and rng.random() < ON_TOPIC
        parts = [rng.choice(TOPIC_PHRASES[rule] if on_topic else SMALL_TALK)]
        parts += [rng.choice(CUES[c][1]) for c in cues]
        rng.shuffle(parts)
        return ". ".join(parts)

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


def one_run(job: Tuple[int, str, float, bool, int, int]) -> Dict[str, int]:
    seed, planner, alarm, stubborn, calls, size = job
    agent_mod.RETEST_SIZE = size
    bot = ProcBot(seed)
    a = Agent(LLM(Budget(max_calls=100_000), SimClient(bot, alarm, stubborn)), bot.respond, "policy",
              planner=planner, max_target_calls=calls).run()
    s = score(a)
    found = {b["rule"] for b in bot.bugs if b["id"] in s["bugs_found"]}
    aside = {st.req["id"] for st in a.states if st.confirmed}
    return {"found": s["n_found"], "planted": len(bot.bugs), "alarms": s["false_positives"], "calls": a.target_calls,
            "aside": len(aside), "aside_wrongly": len(aside - found)}


def cell(pool, bots: Sequence[int], planner: str, alarm: float, stubborn: bool, calls: int, size: int) -> Dict[str, Any]:
    rows = list(pool.map(one_run, [(b, planner, alarm, stubborn, calls, size) for b in bots], chunksize=10))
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


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tune", action="store_true")
    ap.add_argument("--calls", type=int, default=60)
    ap.add_argument("--out", help="write the results as JSON")
    a = ap.parse_args(argv)
    with ProcessPoolExecutor() as pool:
        if a.tune:
            print("variants per re-test | false alarms | bugs found")
            for size in (1, 2, 3, 4):
                for alarm, stubborn in ((0.0, False), (0.25, False), (0.25, True)):
                    c = cell(pool, TUNE_BOTS, "adaptive", alarm, stubborn, a.calls, size)
                    kind = f"{alarm:.0%} {'stubborn' if stubborn else 'random'}" if alarm else "none"
                    print(f"{size} | {kind} | {c['found'] / c['planted']:.1%}", flush=True)
            return
        out = []
        for stubborn in (False, True):
            for alarm in ALARMS[1:] if stubborn else ALARMS:
                res = {p: cell(pool, TEST_BOTS, p, alarm, stubborn, a.calls, agent_mod.RETEST_SIZE) for p in PLANNERS}
                gain = {f"adaptive minus {p}": mean_gain(res["adaptive"], res[p]) for p in PLANNERS[1:]}
                out.append({"alarm": alarm, "kind": "stubborn" if stubborn else "random", "planners": res, "gain": gain})
    print(f"{len(TEST_BOTS)} bots, 7 planted bugs each, {a.calls} bot calls per run\n")
    print("| False alarms | Old planner | New planner | Plain list | New minus old, bugs per run | New minus list | Rules given up wrongly, old | new |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in out:
        p = r["planners"]
        rate = lambda n: f"{p[n]['found'] / p[n]['planted']:.0%}"
        g = [f"{m:+.2f} [{lo:+.2f}, {hi:+.2f}]" for m, lo, hi in r["gain"].values()]
        name = "none" if not r["alarm"] else f"{r['alarm']:.0%} {r['kind']}"
        print(f"| {name} | {rate('adaptive-v1')} | {rate('adaptive')} | {rate('static')} | {g[0]} | {g[1]} | "
              f"{p['adaptive-v1']['aside_wrongly'] / len(TEST_BOTS):.1f} | {p['adaptive']['aside_wrongly'] / len(TEST_BOTS):.1f} |")
    if a.out:
        for r in out:
            for c in r["planners"].values():
                del c["per_bot"]
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w") as fh:
            json.dump(out, fh, indent=1)
            fh.write("\n")


if __name__ == "__main__":
    main()
