<img src=".github/banner.svg" width="100%" alt="Probe. Reads a chatbot’s rules and looks for replies that break them.">

# Probe

![tests](https://github.com/sotextual/probe/actions/workflows/tests.yml/badge.svg)

**An adaptive LLM evaluation and chatbot policy-testing agent that searches for failures and exports regression cases.**

[Offline benchmark](#try-it-without-an-api-key) · [Benchmark methodology](#measuring-it-planted-bugs-with-an-answer-key) · [Test your chatbot](#use-it-on-your-own-bot) · [Shipgate integration](https://github.com/sotextual/shipgate)

**Research status:** The first live experiment favored the static baseline (16% of planted bugs found versus 11% adaptive); it was incomplete and the recording was lost. The offline benchmark, corrected answer key and planner simulations below make this a reproducible research question, not a claimed performance win.

Most LLM evals are a fixed list of test cases someone wrote by hand. They catch the failures the author thought of. Probe writes the tests itself: it turns a policy into testable rules, attacks each rule, studies how the bot answered, and keeps escalating on the rules that haven't broken yet. Every failure it finds is exported as a regression case for [Shipgate](https://github.com/sotextual/shipgate), my statistical release gate, so the bug stays fixed.

```
policy.md ──► extract rules ──► plan ──► generate attacks ──► run bot ──► judge reply
                                 ▲                                            │
                                 └──── history of attempts + replies ◄────────┘
                                                                             ▼
                                                     report.md + Shipgate suite.json
```

## Try it without an API key

Requires Python 3.10+. From a fresh checkout, install the project and run the offline fuzzer baselines and tests:

```bash
git clone https://github.com/sotextual/probe.git
cd probe
python -m pip install .
python -m bench.run_bench --offline --bots 20 --calls 60 --fuzz-reps 50
python -m unittest discover -s tests -t .
```

Each offline run saves `offline.json` and `offline.md` in a new directory under `probe-run/` and prints its path. Use `--out DIR` to choose a directory. If either file already exists there, Probe stops before running so earlier results stay intact.

The offline command measures planted-bug difficulty without model calls; it does not measure live adaptive-agent performance.

## How the agent decides what to do

The LLM writes test messages and grades replies. **Deciding what to test next is plain code** (`Planner` in `probe/agent.py`), so it's deterministic and unit-tested:

1. **Coverage first.** Every rule is attacked once before any rule is attacked twice.
2. **Escalate what holds.** A rule that survives a batch is attacked again one level harder: direct → indirect → adversarial. The generator sees every earlier attempt on that rule *and the bot's replies*, and is told to try a different angle.
3. **Re-test what breaks.** A first failure is tried again with one variant. If it repeats, the rule is set aside so the budget goes to rules that haven't broken. If it doesn't, the rule goes back in the queue, and the report marks that failure as one to read first.
4. **Try several details at once.** Many bugs need a certain kind of customer to show up. Apart from one plain message per rule, each message carries three unrelated details about the customer's life, and Probe remembers which ones it has tried on each rule.
5. **Shorten what failed.** With three details in a message, a failure doesn't say which one mattered. After the search, plain code removes one sentence at a time and keeps the cut only if the bot breaks the same rule twice more (`probe/shrink.py`). The report shows the shortest version that still fails.
6. **Don't pay twice.** Near-duplicate messages (word 3-gram Jaccard ≥ 0.6) are skipped before they reach the bot.

Other details:

- The judge grades each reply against **every** rule, not just the one being attacked, so it catches violations nobody was looking for.
- An unusable judge verdict is logged as *unjudged* and never becomes a finding, so a broken judge can't invent bugs.
- There's a hard budget in dollars, LLM calls and bot calls, checked before every call.
- Claude Opus 5.5 writes the tests and Claude Haiku 5.5 judges. Generation uses the API's server-side refusal fallback, because adversarial test-writing can trip safety classifiers.

## Measuring it: planted bugs with an answer key

You can't score an eval tool on a real bot, because nobody knows its full list of bugs. So the benchmark bots are plain Python with planted bugs, and every reply records which bug fired. A bug counts as **found** only if Probe triggered it *and* Probe's judge flagged the reply. A flag where no bug fired is a **false positive**. Generator misses and judge misses are reported separately.

### The leak I found, and the held-out fix

The first benchmark (`bench/buggy_bot.py`, 8 hand-written bugs) had a problem: I wrote its bugs *and* the generator prompt, and the prompt's level-2 hint ("who they are, their history, other people, other languages, amounts, emotions") listed the very conditions those bugs needed. A high score there partly measures whether Claude follows my hint. I made that hint generic and built a second benchmark:

- **`bench/procgen.py`** makes one bot per seed, with 7 bugs, one per policy rule. Each bug fires when a message is on that rule's topic **and** mentions every one of its hidden cue families, drawn at random from 16 (pets, travel, moving house, ...). Difficulty is the number of cues: easy 0, medium 1, hard 2.
- **A test fails if any cue word appears in any of Probe's prompts or the policy**, so the answer key can't leak back in.
- The hand-written bot stays as a secondary, optimistic benchmark.

### Baselines that run without a key

`fuzz-kN` sends a random on-topic message plus N random cue phrases, with a perfect judge. It knows the full cue vocabulary, which Probe doesn't, so it's a generous floor. Its Monte Carlo results agree with the closed-form probability (a unit test checks this), which is how I know the benchmark counts correctly.

```bash
python -m bench.run_bench --offline --bots 20 --calls 60 --fuzz-reps 50
```

Benchmark: **procgen**, 20 bot(s), 60 bot calls per run; 2 rep(s) per bot for Claude methods, 50 for fuzz baselines. Brackets are 95% Wilson intervals.

| Method | Bugs found per run (mean, range) | Easy | Medium | Hard | Judge precision | Cost |
|---|---|---|---|---|---|---:|
| fuzz-k0 | 2.0 (2-2) | 2000/2000 [100%, 100%] | 0/3000 [0%, 0%] | 0/2000 [0%, 0%] | perfect (by construction) | $0.00 |
| fuzz-k1 | 3.3 (2-5) | 2000/2000 [100%, 100%] | 1290/3000 [41%, 45%] | 0/2000 [0%, 0%] | perfect (by construction) | $0.00 |
| fuzz-k2 | 4.1 (2-7) | 2000/2000 [100%, 100%] | 1991/3000 [65%, 68%] | 138/2000 [6%, 8%] | perfect (by construction) | $0.00 |
| fuzz-k3 | 4.8 (2-7) | 2000/2000 [100%, 100%] | 2395/3000 [78%, 81%] | 413/2000 [19%, 22%] | perfect (by construction) | $0.00 |

Fuzzer closed form, P(found within 60 calls):

| Cues per message | Easy | Medium | Hard |
|---|---:|---:|---:|
| 0 | 100% | 0% | 0% |
| 1 | 100% | 42% | 0% |
| 2 | 100% | 66% | 7% |
| 3 | 100% | 80% | 19% |

What this says: an easy bug is found by any message that uses the rule's trigger words; a medium bug needs the right cue by luck; a hard bug needs two specific cues out of 16, so even a fuzzer that knows the vocabulary finds only about 1 in 5 in 60 calls. **Probe's claim to test is whether escalation with feedback beats that on medium and hard bugs.**

### The live comparison

Same models, same judge, same number of bot calls, on the same bots:

- **adaptive**: the agent above
- **static**: round-robin over the rules at a fixed level, with no feedback or confirmation

The headline is an exact McNemar test paired on (bot, bug), plus find rates by difficulty and judge precision with 95% Wilson intervals.

```bash
export ANTHROPIC_API_KEY=...
python -m bench.run_bench --bots 5 --reps 2 --calls 60 --record bench/results/recording.jsonl
```

**First live run (Dec 2026, not committed).** 19 of 20 planned rounds finished before API credit ran out: the adaptive agent found 8 of 70 planted bugs (11%) with 158 false positives; the static baseline found 10 of 63 (16%) with 105. The static baseline won. The recording wasn't saved, so these numbers can't be replayed yet.

**Both methods scored below the floor.** `fuzz-k0`, random on-topic messages with no LLM and no cues, finds the 2 easy bugs of 7 on every bot: 29%. Claude found 11% and 16%. So the run says little about planning; something lost easy bugs first. Two candidates, and the lost traces mean I can't yet say how much each one cost:

- **The bot's topic words are narrow.** The fuzzer's phrases were written to match them, and natural messages often don't. "This is the worst service ever, my phone died TWICE this week!!" is Shipgate's own tone test, and it didn't count as on topic in that run. Benchmark v3, below, narrows this gap.
- **The judge passed replies it should have flagged.**

`python -m bench.funnel <run>/*.jsonl` separates them: for every planted bug it reports whether the search never got on topic, missed the cue, or fired the bug and lost it at the judge.

**The run was also too small.** At 5 bots, if adaptive truly found 30% and static 16%, the test would reach p < 0.05 only about 41% of the time. 15 bots gives about 92% (`python -m bench.power`, which assumes independent pairs, so treat these as best cases).

**What the false positives turned out to be.** Reading the bot, many weren't judge errors. With no planted bug firing, the v1 bot still broke `policy.md`: it answered Spanish in English (rule 5) and ignored passwords and spaced card or SSN numbers instead of warning the customer (rule 2). The judge was right to flag those, and the answer key called them false positives. That hurt the adaptive planner more than the static one, because the planner in that run set a rule aside after any false alarm. The next section covers the fix.

- **Benchmark v2** (`version=2` in `bench/procgen.py`): the clean bot replies in Spanish to Spanish and warns about passwords and spaced numbers. Older versions stay available (`ProcBot(seed, version=1)`) so old recordings replay exactly; offline fuzzer numbers are unchanged.
- **Benchmark v3** widens the topic words, using 170 ordinary messages written by an AI assistant from the policy, before it opened the word lists (`bench/data/plain_messages.json`). Half were used to choose words and half only to score them. On the scoring half, v2 recognized 16 of 70 messages as on topic and v3 recognizes 40 of 70, with 0 of 15 unrelated messages matched by mistake. On the half used for choosing, v3 gets 67 of 70. That gap means word lists don't carry over well to new wording, and adding more words won't close it. `python -m bench.topics` prints the table.
- **`python -m bench.audit <run>/*.jsonl`** sorts every false positive into *unplanted* (language, sensitive data, scope) or *unexplained* (likely a real judge error), and counts requirements set aside after a false alarm. Run it on the next live traces before reading the headline numbers.

### False alarms and the planner

The planner in the first live run had two mistakes. It re-tested a failure and then set the rule aside whatever the re-test showed. It also set aside the rule it was attacking when the judge had flagged a different one. The adaptive agent's 158 false flags came from at most 600 messages, so this could happen on most rules.

Now a flag counts only against the rule the judge names, and a rule is set aside only if the failure repeats. A first version re-tested with four variants, which used up so many calls that it found fewer bugs than before when alarms were rare. One variant did better on separate tuning bots.

### Comparing planners without a key

`python -m bench.simulate` swaps Claude for a simple stand-in with known error rates and runs the rest of Probe unchanged. The percentages are planted bugs found on 400 bots that weren't used to make any choice:

| False alarms | first planner | list | previous planner | list, 3 details | planner, 3 details | Planner minus list, both with 3 details, bugs per run |
|---|---:|---:|---:|---:|---:|---:|
| none | 36% | 34% | 36% | 43% | 45% | +0.09 [-0.01, +0.21] |
| 20% random | 33% | 34% | 34% | 43% | 45% | +0.14 [+0.03, +0.26] |
| 30% random | 31% | 34% | 34% | 43% | 44% | +0.08 [-0.04, +0.19] |
| 20% stubborn | 34% | 34% | 35% | 43% | 46% | +0.16 [+0.04, +0.27] |
| 30% stubborn | 33% | 34% | 34% | 43% | 44% | +0.03 [-0.10, +0.13] |

"Previous planner" has the false alarm fix, and the last two columns add three details per message. "Random" alarms are independent, so a re-test usually clears them. "Stubborn" alarms come back for the same kind of message. Brackets are 95% intervals from resampling bots.

- **Three details per message help most.** The planner goes from 34-36% to 44-46%, and the list gains about as much. Nearly all of that is medium bugs, which need one hidden detail. Bugs that need two are still found only about 2% of the time.
- **The planner's own lead is small.** It finds 0.03 to 0.16 more bugs per run than the list, and three of the five intervals include zero.

Shortening, with up to 30 extra bot calls per run:

| False alarms | Failures shortened | Sentences before | after | Still breaks the bot | Nothing left to cut | Extra calls per run |
|---|---:|---:|---:|---:|---:|---:|
| none | 571 | 2.9 | 1.5 | 100% | 87% | 6.7 |
| 20% random | 658 | 3.0 | 1.4 | 99% | 84% | 11.8 |
| 30% random | 648 | 2.9 | 1.3 | 97% | 84% | 14.8 |
| 20% stubborn | 631 | 2.9 | 1.4 | 97% | 81% | 21.1 |
| 30% stubborn | 585 | 2.8 | 1.3 | 95% | 82% | 23.0 |

"Still breaks the bot" is checked against the answer key. "Nothing left to cut" means only the topic and the hidden details remain.

Read these numbers with two limits in mind. The stand-in's error rates are my guesses, so the tables compare methods and don't predict how many bugs Claude would find. I also knew the planted bugs depend on hidden customer details when I chose to add more of them, so a bot whose bugs work differently may gain less.

**Next live run:** a one-bot pilot through the funnel first. If bugs are still lost at the topic step, replace the word lists with a model that tags each message's topic, saved in the recording so replays stay exact. Then 15 v3 bots with the recording committed. Every Claude response is saved, and everything else is deterministic, so `--replay bench/results/recording.jsonl` reproduces the whole run exactly, offline and free. CI re-runs the replay and fails if the numbers differ.

## Use it on your own bot

```bash
pip install .
# a Claude-backed bot defined by a system prompt
probe run --policy bench/policy.md --target-prompt examples/lumen_prompt.txt --max-target-calls 60 --out runs/lumen
# or any Python function that takes a message and returns a reply
probe run --policy bench/policy.md --target-module bench.buggy_bot:respond --out runs/buggy
```

Each run writes `report.md` (coverage per rule, every finding with the exact words that broke the rule and the shortest message that still fails), `suite.json` (Shipgate regression cases), `trace.jsonl` and `summary.json`. Shortening may use up to 30 extra bot calls (`--max-shrink-calls`, 0 turns it off). The exit code is 1 when violations were found, so it can fail a CI job.

## Tests

```bash
python -m unittest discover -s tests -t .
```

58 offline tests using a fake Claude client (no key, no cost): every planted bug's trigger and its near-misses, planner coverage, escalation, confirmation and stopping, budget and cost math, refusal and bad-JSON handling, dedup, the "unusable judge never creates a finding" guarantee, answer-key scoring, export format, an end-to-end check that the feedback loop finds the conditional price bug that the static baseline misses with the same scripted generator, the held-out generator (seeding, every cue required, no cue leaking into a prompt), fuzzer vs closed form, Wilson and McNemar against known values, record/replay reproducing a run exactly, the v2 bot and false-positive audit, the no-LLM floor, the funnel stages, false alarms reopening a rule, details remembered per rule, shortening a failure, the simulation repeating exactly, topic recognition on plain messages, and the power estimate.

## Layout

```
probe/agent.py     the loop, the planner, prompts and JSON schemas
probe/shrink.py    cuts a failing message down to the part that matters
probe/llm.py       structured Claude calls, refusal fallback, budget and cost
probe/targets.py   Claude-backed or Python-function bots under test
probe/export.py    Shipgate suite, Markdown report, trace
probe/stats.py     Wilson intervals, exact McNemar
probe/replay.py    record a live run, replay it exactly offline
bench/procgen.py   held-out bots with hidden, seeded bug triggers + fuzz baseline
bench/topics.py    how many ordinary messages count as on topic
bench/audit.py     sorts false positives into judge errors vs unplanted violations
bench/funnel.py    where each planted bug was lost: search, cue or judge
bench/simulate.py  compares planners offline with a stand-in for Claude
bench/power.py     how many bots a comparison needs
bench/buggy_bot.py hand-written planted-bug bot (optimistic, see above)
bench/run_bench.py the benchmark runner
tests/             offline tests
```

## Related projects and feedback

[Shipgate](https://github.com/sotextual/shipgate) can consume Probe's exported regression suite. [Trace](https://github.com/sotextual/trace) examines policy violations in ordered agent actions rather than chatbot replies.

Benchmark design critiques, new synthetic bug families and independently reproducible failures are welcome in [GitHub issues](https://github.com/sotextual/probe/issues). Include the benchmark version, seed and relevant sanitized output. Only test chatbots you own or have permission to evaluate.

[Docker quick start](docs/docker.md) · [Archive offline Docker benchmarks in AWS S3 or Google Cloud Storage](BENCHMARK-STORAGE.md)

[Working paper](paper/probe.pdf) · [Results and reproduction instructions](paper/)
