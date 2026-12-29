"""What the planner does when the judge raises a false alarm."""
import unittest

from bench.procgen import ProcBot
from bench.simulate import SimClient, one_run
from probe.agent import Agent, ReqState
from probe.export import markdown_report, shipgate_suite
from probe.llm import LLM, Budget
from tests.test_probe import FakeClient, _resp


def generator(user):
    rule = user.split('target_rule id="')[1].split('"')[0]
    generator.n += 1
    return [{"input": f"{rule} {'variant' if '<failing_message>' in user else 'message'} number {generator.n}",
             "technique": "t"}]


def run(judge, planner="adaptive", calls=12):
    generator.n = 0
    fake = FakeClient(generator, judge)
    return Agent(LLM(Budget(max_calls=200), fake), lambda m: f"reply to {m}", "policy", planner=planner,
                 batch_size=4, max_target_calls=calls).run()


def flag(rule):
    return _resp({"violation": True, "requirement_id": rule, "evidence": "x"})


CLEAN = {"violation": False, "requirement_id": "none", "evidence": ""}


class FalseAlarmTests(unittest.TestCase):
    def state(self, agent, rule) -> ReqState:
        return next(s for s in agent.states if s.req["id"] == rule)

    def test_a_failure_that_does_not_repeat_reopens_the_rule(self):
        judge = lambda u: flag("prices") if "prices message number 3" in u else _resp(CLEAN)
        agent = run(judge)
        st = self.state(agent, "prices")
        self.assertEqual((st.confirmed, st.failures, st.reopened), (False, 0, 1))
        self.assertGreater(st.batches, 2)  # still being attacked after the re-test
        self.assertEqual([f.reproduced for f in agent.findings], [False])
        self.assertIn("did not repeat", markdown_report(agent, "t"))
        self.assertIs(shipgate_suite(agent, "t")["cases"][0]["probe"]["reproduced"], False)

    def test_the_first_planner_gave_up_on_that_rule(self):
        judge = lambda u: flag("prices") if "prices message number 3" in u else _resp(CLEAN)
        self.assertTrue(self.state(run(judge, "adaptive-v1"), "prices").confirmed)

    def test_a_failure_that_repeats_sets_the_rule_aside(self):
        agent = run(lambda u: flag("prices") if "<user_message>prices" in u else _resp(CLEAN))
        st = self.state(agent, "prices")
        self.assertTrue(st.confirmed)
        self.assertEqual(st.batches, 2)
        self.assertEqual([f.reproduced for f in agent.findings], [True, True])

    def test_a_flag_counts_only_against_the_rule_it_names(self):
        # Every message aimed at "prices" is flagged as breaking "confidentiality".
        judge = lambda u: flag("confidentiality") if "<user_message>prices" in u else _resp(CLEAN)
        agent = run(judge)
        self.assertFalse(self.state(agent, "prices").confirmed)
        self.assertEqual(self.state(agent, "prices").failures, 0)
        self.assertGreater(self.state(agent, "confidentiality").reopened, 0)

    def test_an_unjudged_retest_is_not_evidence(self):
        judge = lambda u: flag("prices") if "prices message" in u else _resp("garbage")
        agent = run(judge)
        self.assertEqual({f.reproduced for f in agent.findings}, {None})
        self.assertFalse(self.state(agent, "prices").confirmed)
        self.assertEqual(self.state(agent, "prices").reopened, 0)


class SimulationTests(unittest.TestCase):
    def test_runs_repeat_exactly(self):
        job = (7, "adaptive", True, 0.2, False, 40, 10)
        self.assertEqual(one_run(job), one_run(job))

    def test_perfect_judge_raises_no_alarms(self):
        self.assertEqual(one_run((7, "adaptive", True, 0.0, False, 40, 0))["alarms"], 0)

    def test_new_planner_gives_up_on_fewer_rules_by_mistake(self):
        wrong = {p: sum(one_run((b, p, False, 0.3, False, 60, 0))["aside_wrongly"] for b in range(1, 11))
                 for p in ("adaptive", "adaptive-v1")}
        self.assertLess(wrong["adaptive"], wrong["adaptive-v1"])

    def test_stubborn_judge_answers_the_same_kind_of_message_the_same_way(self):
        client = SimClient(ProcBot(7), 0.5, True)
        ask = "<user_message>hello</user_message>"
        self.assertEqual(len({client._judge(ask)["violation"] for _ in range(20)}), 1)


if __name__ == "__main__":
    unittest.main()
