import hashlib
import tempfile
import unittest
from pathlib import Path

from arcloom import Profile
from arcloom.contracts import Decision, Observation, Reply, Task, ToolCall
from arcloom_skills import adherence, local_skills


class Read:
    name = "fixture"
    def decide(self, ctx):
        if not ctx.history and ctx.tools:
            return Decision(ToolCall(ctx.tools[0].name, {}))
        return Decision(Reply("end"))


class Pins(unittest.TestCase):
    def test_changed_body_disabled_and_dependency(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"demo").mkdir()
            file = root/"demo"/"SKILL.md"
            header = "---\nname: demo\ndescription: test\n"
            file.write_text(header+"---\nfirst", encoding="utf8")
            pins = {"demo": hashlib.sha256(b"first").hexdigest()}
            def run(**opts):
                p = Profile("test", Read(), plugins=(local_skills(root, **opts),))
                return p.build().run(Task("t","read"))
            self.assertEqual(run(pins=pins).state.history[0].result["instructions"], "first")
            file.write_text(header+"---\nold", encoding="utf8")
            self.assertEqual(run(pins=pins).state.history[0].failure.code, "skill_revision_changed")
            self.assertFalse(run(approved=[]).tool_calls)
            file.write_text(header+"requires-tools: [lookup]\n---\nfirst", encoding="utf8")
            self.assertFalse(run(pins=pins).tool_calls)

    def test_activation_and_order(self):
        load = Observation("load_skill__sample", {"sha256":"id"})
        read = Observation("lookup", {})
        for history, status in [([read],"not_loaded"),([read,load],"loaded_only"),([load,read],"followed")]:
            self.assertEqual(adherence(history,"sample",["lookup"]),status)
