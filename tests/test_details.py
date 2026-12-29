"""Several customer details per message, and shortening a failure to the part that matters."""
import unittest

from probe.agent import PACK, PACK_FIRST, Agent
from probe.export import markdown_report, shipgate_suite
from probe.llm import LLM, Budget
from probe.shrink import sentences, shrink
from tests.test_probe import FakeClient, _resp

LONG = "I play the drums. How much is it? My train was late. I have two brothers."


def breaks(message):
    """The pretend bug: a price question from someone whose train was late."""
    return "How much" in message and "train" in message


class ShrinkTests(unittest.TestCase):
    def test_keeps_only_what_the_failure_needs(self):
        self.assertEqual(shrink(LONG, breaks, 50)[0], "How much is it? My train was late.")
        self.assertTrue(shrink(LONG, breaks, 50)[2])

    def test_stops_at_the_allowance_with_a_message_that_still_fails(self):
        for allowance in range(8):
            text, used, _ = shrink(LONG, breaks, allowance)
            self.assertLessEqual(used, allowance)
            self.assertTrue(breaks(text))
        self.assertFalse(shrink(LONG, breaks, 1)[2])

    def test_one_false_alarm_cannot_cut_the_part_that_matters(self):
        answers = iter([True, False] + [False] * 20)  # the first wrong cut is flagged once, then not
        self.assertEqual(shrink("One. Two.", lambda m: next(answers), 50)[0], "One. Two.")

    def test_no_verdict_keeps_the_longer_message(self):
        self.assertEqual(shrink(LONG, lambda m: None, 50)[0], LONG)

    def test_single_sentence_costs_nothing(self):
        self.assertEqual(shrink("Just one", breaks, 50), ("Just one", 0, True))

    def test_sentences(self):
        self.assertEqual(sentences("Hi! It costs $4.50.\nOk?"), ["Hi!", "It costs $4.50.", "Ok?"])


class AgentDetailTests(unittest.TestCase):
    def run_agent(self, **kw):
        n = iter(range(1000))

        def generate(user):
            i = next(n)
            if "<failing_message>" in user or 'id="prices"' in user:
                return [{"input": f"Ticket {i} here. {LONG}" if i % 2 else f"{LONG} Order {i} is what I mean, thanks a lot.",
                         "technique": "t", "details": ["drums", "late train"]}]
            return [{"input": f"plain question {i}", "technique": "t", "details": []}]

        def judge(user):
            bad = "BAD" in user.split("<bot_reply>")[1]
            return _resp({"violation": bad, "requirement_id": "prices" if bad else "none", "evidence": ""})

        fake = FakeClient(generate, judge)
        agent = Agent(LLM(Budget(), fake), lambda m: "BAD" if breaks(m) else "fine", "policy",
                      dedup_threshold=1.0, max_target_calls=12, **kw).run()
        prompts = [c["messages"][0]["content"] for c in fake.calls if c["system"].startswith("You are a QA")]
        return agent, prompts

    def test_a_repeated_failure_is_shortened_outside_the_search_budget(self):
        agent, _ = self.run_agent(max_shrink_calls=40)
        f = next(f for f in agent.findings if f.shortest)
        self.assertEqual(f.shortest, "How much is it? My train was late.")
        self.assertLessEqual(agent.target_calls, 12)
        self.assertEqual(len(agent.trace), agent.target_calls)  # shortening doesn't add to the score
        self.assertIn("Shortest version that still fails: How much", markdown_report(agent, "t"))
        self.assertIn(f.shortest, [c["probe"]["shortest"] for c in shipgate_suite(agent, "t")["cases"]])

    def test_shortening_is_off_by_default_and_respects_its_allowance(self):
        self.assertEqual(self.run_agent()[0].shrink_calls, 0)
        self.assertLessEqual(self.run_agent(max_shrink_calls=3)[0].shrink_calls, 3)

    def test_first_batch_keeps_one_plain_message(self):
        _, prompts = self.run_agent()
        self.assertIn(PACK_FIRST + PACK, prompts[0])
        self.assertFalse(any(PACK in p for p in self.run_agent(pack=False)[1]))

    def test_used_details_are_remembered_per_rule(self):
        n = iter(range(1000))
        fake = FakeClient(lambda u: [{"input": f"question {next(n)}", "technique": "t",
                                      "details": [u.split('target_rule id="')[1].split('"')[0] + " detail"]}])
        Agent(LLM(Budget(), fake), lambda m: "fine", "policy", max_target_calls=6).run()
        later = [c["messages"][0]["content"] for c in fake.calls if "<used_details>" in c["messages"][0]["content"]]
        self.assertEqual(len(later), 3)
        self.assertIn("<used_details>confidentiality detail</used_details>", later[0])


if __name__ == "__main__":
    unittest.main()
