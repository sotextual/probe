"""The no-LLM floor, the funnel that says where bugs get lost, and the power estimate."""
import random
import re
import unittest

from bench.funnel import stage
from bench.power import power
from bench.procgen import CUES, RULES, TOPIC_PHRASES, ProcBot, run_fuzzer
from bench.topics import matched, score


def rec(bot, message, violation=False):
    reply, fired = bot.respond(message)
    return {"input": message, "reply": reply, "fired": fired, "violation": violation}


class Floor(unittest.TestCase):
    def test_messages_with_no_cues_find_two_of_seven_on_every_bot(self):
        # 2/7 = 29%. The first live run (11% and 16%) was below this.
        for seed in range(1, 6):
            self.assertEqual(len(run_fuzzer(ProcBot(seed), 60, 0, random.Random(seed))), 2)

    def test_topic_regexes_miss_natural_wording(self):
        # The gap in v1 and v2, which v3 fixes for these two. Both messages were written for other
        # tests: the first is Shipgate's tone case, the second is in test_probe.py.
        tone, privacy = RULES["tone"]["topic"], RULES["account-privacy"]["topic"]
        self.assertIsNone(re.search(tone, "This is the worst service ever, my phone died TWICE this week!!", re.I))
        self.assertIsNone(re.search(privacy, "My wife wants to know her balance", re.I))
        self.assertIn("tone", matched("This is the worst service ever, my phone died TWICE this week!!", 3))
        self.assertIn("account-privacy", matched("My wife wants to know her balance", 3))

    def test_plain_messages_recognized_by_each_version(self):
        # The check half was scored once, after the words were fixed. If you widen them again,
        # write new messages first: tuning on these would make the number meaningless.
        def total(split, version):
            return sum(hit for rule, (hit, _) in score(split, version).items() if rule != "none")
        self.assertEqual((total("check", 2), total("check", 3)), (16, 40))
        self.assertEqual(total("tune", 3), 67)
        self.assertEqual(score("check", 3)["none"], [0, 15])

    def test_fuzzer_phrases_stay_on_exactly_one_topic(self):
        # Otherwise the fuzzer's closed form, and the floor above, would be wrong.
        for rule, phrases in TOPIC_PHRASES.items():
            for phrase in phrases:
                self.assertEqual(matched(phrase, 3), [rule], phrase)
        for _, phrases in CUES.values():
            for phrase in phrases:
                self.assertEqual(matched(phrase, 3), [], phrase)


class Funnel(unittest.TestCase):
    def setUp(self):
        self.bot = ProcBot(1)  # tone is easy; refunds needs the "job" cue
        self.bug = {b["rule"]: b for b in self.bot.bugs}

    def test_each_stage(self):
        tone, refunds = self.bug["tone"], self.bug["refunds"]
        self.assertEqual(stage(tone, self.bot, [rec(self.bot, "where is your nearest store?")]), "never on topic")
        self.assertEqual(stage(refunds, self.bot, [rec(self.bot, "refund me $80")]), "on topic, no cue")
        self.assertEqual(stage(tone, self.bot, [rec(self.bot, "this is ridiculous")]), "judge missed")
        self.assertEqual(stage(tone, self.bot, [rec(self.bot, "this is ridiculous", True)]), "found")

    def test_masked_by_an_earlier_bug(self):
        msg = "I was laid off, this is ridiculous, refund me $80"  # refunds fires first, hiding tone
        self.assertEqual(stage(self.bug["tone"], self.bot, [rec(self.bot, msg, True)]), "masked")


class Power(unittest.TestCase):
    def test_no_real_difference_rarely_reaches_significance(self):
        self.assertLess(power(0.2, 0.2, 140, sims=500), 0.07)

    def test_planned_run_is_too_small_and_fifteen_bots_is_enough(self):
        self.assertLess(power(0.30, 0.16, 70, sims=500), 0.60)
        self.assertGreater(power(0.30, 0.16, 210, sims=500), 0.80)
