import hashlib
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from arcloom_documents import DOCUMENT_PROFILE
from arcloom.contracts import Decision, Reply, Task, ToolCall
from arcloom.loops import ToolLoop


class LocalSkillsTests(unittest.TestCase):
    def setUp(self):
        from arcloom_skills import local_skills

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        skill_dir = root / "evidence"
        skill_dir.mkdir()
        self.path = skill_dir / "SKILL.md"
        self.header = "---\nname: evidence\ndescription: >\n  Cite supporting documents.\n---\n"
        self.body = "Look up the policy and include its evidence ID."
        self.path.write_text(self.header + self.body, encoding="utf-8")
        self.profile = replace(DOCUMENT_PROFILE, plugins=(local_skills(root),), loop=ToolLoop())

    def test_only_metadata_is_visible_until_activation(self):
        contexts = []

        class InspectModel:
            name = "inspect@1"

            def decide(self, context):
                contexts.append(context)
                if not context.history:
                    return Decision(ToolCall("load_skill__evidence", {}))
                return Decision(Reply("done"))

        events = []
        result = replace(self.profile, model=InspectModel()).build(events.append).run(Task("id", "policy"))
        self.assertIn("Cite supporting documents", str(contexts[0]))
        self.assertNotIn(self.body, str(contexts[0]))
        observed = contexts[1].history[0].result
        self.assertEqual(observed["instructions"], self.body)
        self.assertEqual(observed["sha256"], hashlib.sha256(self.body.encode()).hexdigest())
        started = [event for event in events if event.kind == "tool_started"]
        self.assertEqual([event.details["tool"] for event in started], ["load_skill__evidence"])
        self.assertEqual(result.tool_calls, 1)

    def test_unselected_skill_does_not_load_its_body(self):
        self.path.write_text(self.header, encoding="utf-8")  # An activated empty body would fail.
        result = self.profile.build().run(Task("shipping", "How long does standard shipping take?"))
        self.assertEqual([entry.tool for entry in result.state.history], ["search_documents"])
        self.assertEqual(result.status, "completed")

    def test_invalid_metadata_identifies_its_file(self):
        self.path.write_text("---\nname: other\ndescription: Test\n---\nSteps.", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "SKILL.md"):
            self.profile.build().run(Task("bad", "policy"))
