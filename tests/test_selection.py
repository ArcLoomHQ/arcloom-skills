import tempfile
import unittest
from pathlib import Path

from arcloom import Profile
from arcloom.contracts import Decision, Reply, Task, ToolCall
from arcloom_skills import discover, local_skills, select_skills


class Selection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, fields in (("a", "conflicts: [b]"), ("b", "scenarios: [report]"),
                             ("c", "requires-tools: [lookup]"), ("d", "requires-permissions: [read]")):
            path = self.root / name / "SKILL.md"
            path.parent.mkdir()
            path.write_text(f"---\nname: {name}\ndescription: demo\n{fields}\n---\ntest", encoding="utf8")

    def test_order_and_reasons(self):
        skills = discover(self.root)
        chosen, skipped = select_skills(skills, tools=[])
        self.assertEqual([s.name for s in chosen], ["a"])
        self.assertEqual(skipped, {"b": "scenario", "c": "tools", "d": "permission"})
        chosen, skipped = select_skills(skills, tools=["lookup"], scenario="report",
                                        grants=["read"], priority=["b"])
        self.assertEqual([s.name for s in chosen], ["b", "c", "d"])
        self.assertEqual(skipped, {"a": "conflict"})

    def test_hidden_loader_cannot_be_called_by_guessing(self):
        class Model:
            name = "test"

            def decide(self, view):
                return Decision(Reply("done") if view.history else ToolCall("load_skill__c", {}))

        result = Profile("test", Model(), plugins=(local_skills(self.root),)).build().run(Task("t", "ask"))
        self.assertEqual(result.tool_calls, 0)
        self.assertEqual(result.state.history[0].failure.code, "skill_dependencies_missing")
