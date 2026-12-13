"""Walk through skill activation and document lookup with an offline model."""

from dataclasses import replace
from pathlib import Path

from arcloom_documents import DOCUMENT_PROFILE, DocumentModel
from arcloom.contracts import Decision, Observation, Task, ToolCall
from arcloom.loops import ToolLoop
from arcloom_jsonl import JsonlTrace
from arcloom_skills import local_skills


class SkillModel(DocumentModel):
    name = "mock-skill-activation@1"

    def decide(self, context):
        if "return" in context.task.request.lower() and not context.history:
            for tool in context.tools:
                if tool.name == "load_skill__return-policy":
                    return Decision(ToolCall(tool.name, {}))
        return super().decide(context)


def main():
    catalog = Path(__file__).resolve().parent / "catalog"
    trace = JsonlTrace(Path("results/traces"))
    profile = replace(
        DOCUMENT_PROFILE, name="documents-with-skills", model=SkillModel(),
        loop=ToolLoop(), plugins=(local_skills(catalog),),
    )
    harness = profile.build(trace)
    for task in (
        Task("returns", "Can I return unopened items?"),
        Task("shipping", "How long does standard shipping take?"),
    ):
        result = harness.run(task)
        calls = [entry for entry in result.state.history if isinstance(entry, Observation)]
        print(f"{task.task_id}: {' -> '.join(entry.tool for entry in calls)}")
        for entry in calls:
            if entry.result and "skill" in entry.result:
                print(f"  Skill: {entry.result['skill']}  SHA-256: {entry.result['sha256']}")
        print(f"  {result.answer}\n  Trace: {trace.path_for(result.run_id)}")


if __name__ == "__main__":
    main()
