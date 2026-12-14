"""Expose local Agent Skills as discoverable, on-demand instruction loaders."""

import hashlib
import re
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Mapping, TextIO, Optional

import yaml

from arcloom.contracts import Tool, ToolFailure, ToolInvocation, ToolSpec
from arcloom.plugins import Plugin, PluginContext


def read_metadata(stream: TextIO) -> dict:
    if stream.readline().rstrip("\r\n") != "---":
        raise ValueError(f"Missing SKILL.md frontmatter: {stream.name}")
    lines = []
    for line in stream:
        if line.rstrip("\r\n") == "---":
            metadata = yaml.safe_load("".join(lines))
            if isinstance(metadata, dict):
                return metadata
            break
        lines.append(line)
    raise ValueError(f"Invalid SKILL.md frontmatter: {stream.name}")


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path
    requires: tuple = ()
    revision: Optional[str] = None
    scenarios: tuple = ()
    permissions: tuple = ()
    conflicts: tuple = ()
    root: Optional[Path] = None

    def load(self, arguments: Mapping[str, object], invocation: ToolInvocation) -> Mapping[str, object]:
        try:
            if self.root and not self.path.resolve().is_relative_to(self.root):
                raise ToolFailure("skill_catalog_changed")
            with self.path.open(encoding="utf-8-sig") as stream:
                metadata = read_metadata(stream)
                if metadata.get("name") != self.name or metadata.get("description") != self.description:
                    raise ToolFailure("skill_catalog_changed")
                for key, expected in (("requires-tools", self.requires), ("scenarios", self.scenarios),
                                      ("requires-permissions", self.permissions), ("conflicts", self.conflicts)):
                    if metadata.get(key, []) != list(expected):
                        raise ToolFailure("skill_catalog_changed")
                instructions = stream.read().strip()
        except (OSError, ValueError, yaml.YAMLError) as error:
            raise ToolFailure("skill_unreadable") from error
        if self.revision and hashlib.sha256(instructions.encode("utf8")).hexdigest() != self.revision:
            raise ToolFailure("skill_revision_changed")
        if not instructions:
            raise ToolFailure("empty_skill")
        return {
            "skill": self.name, "instructions": instructions,
            "sha256": hashlib.sha256(instructions.encode("utf-8")).hexdigest(),
        }


def discover(directory: Path) -> list[Skill]:
    if not directory.is_dir():
        raise ValueError(f"Skill directory does not exist: {directory}")
    skills = []
    for path in sorted(directory.glob("*/SKILL.md")):
        if not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError("Skill outside its root")
        with path.open(encoding="utf-8-sig") as stream:
            metadata = read_metadata(stream)
        name, description = metadata.get("name"), metadata.get("description")
        if name != path.parent.name or len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError(f"Invalid skill name in {path}")
        if not isinstance(description, str) or not description.strip() or len(description) > 1024:
            raise ValueError(f"Invalid skill description in {path}")
        options = []
        for field in ("requires-tools", "scenarios", "requires-permissions", "conflicts"):
            keys = metadata.get(field, [])
            if (not isinstance(keys, list) or any(not isinstance(key, str) or not key.strip() for key in keys)
                    or len(set(keys)) != len(keys) or (field == "conflicts" and name in keys)):
                raise ValueError(f"Invalid {field} in {path}")
            options.append(tuple(keys))
        needs, scenarios, permissions, conflicts = options
        skills.append(Skill(name, description, path, needs, None, scenarios, permissions, conflicts,
                            directory.resolve()))
    return skills


def select_skills(skills, *, scenario=None, grants=(), tools=None, priority=()):
    """Return eligible skills and stable skip codes. Explicit priority wins, then name."""
    if any(isinstance(group, str) for group in (priority, grants, tools)):
        raise TypeError("Expected collections of names")
    ranks = {name: i for i, name in enumerate(priority)}
    available = None if tools is None else set(tools)
    permissions = set(grants)
    chosen, skipped = [], {}
    for item in sorted(skills, key=lambda entry: (ranks.get(entry.name, len(ranks)), entry.name)):
        if item.scenarios and scenario not in item.scenarios:
            skipped[item.name] = "scenario"
        elif not permissions.issuperset(item.permissions):
            skipped[item.name] = "permission"
        elif available is not None and not available.issuperset(item.requires):
            skipped[item.name] = "tools"
        elif any(item.name in other.conflicts or other.name in item.conflicts for other in chosen):
            skipped[item.name] = "conflict"
        else:
            chosen.append(item)
    return tuple(chosen), skipped


def _register(directory, approved, pins, policy, ctx):
    from dataclasses import replace

    candidates = [skill for skill in discover(directory)
                  if (approved is None or skill.name in approved) and (pins is None or skill.name in pins)]
    chosen, _ = select_skills(candidates, **policy)
    for candidate in chosen:
        skill = replace(candidate, revision=pins.get(candidate.name) if pins is not None else None)
        spec = ToolSpec(f"load_skill__{skill.name}", f"Load task instructions. {skill.description}", ())
        ctx.add_tool(Tool(spec, "skill-loader@1" + ("/" + skill.revision if skill.revision else ""),
                          skill.load, effect="read", parallel_safe=True))
        if skill.requires:
            ctx.add_extension(_dependency_guard(skill, spec))


def _dependency_guard(skill, spec):
    from arcloom.contracts import Failure
    from arcloom.services import Extension
    from dataclasses import replace
    ready = False

    def filter_specs(view):
        nonlocal ready
        ready = {tool.name for tool in view.tools}.issuperset(skill.requires)
        if ready:
            return view
        return replace(view, tools=tuple(t for t in view.tools if t.name != spec.name))

    def verify(call):
        if call.name == spec.name and not ready:
            return Failure("skill_dependencies_missing")
        return call

    return Extension("skill-requires/" + skill.name, before_model=filter_specs, before_tool=verify)


def local_skills(directory: Path, *, approved=None, pins=None, scenario=None, grants=(),
                 tools=None, priority=()) -> Plugin:
    """Optionally select explicit names and pin the SHA-256 of each approved skill body."""
    import json
    if isinstance(approved, str):
        raise TypeError("Expected a collection of approved skills")
    allowed = None if approved is None else tuple(sorted(approved))
    pins = None if pins is None else dict(pins)
    if pins is not None and not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in pins.values()):
        raise ValueError("Expected SHA-256 pins")
    if any(isinstance(group, str) for group in (grants, tools, priority)):
        raise TypeError("Expected collections of names")
    policy = dict(scenario=scenario, grants=sorted(grants), tools=None if tools is None else sorted(tools),
                  priority=tuple(priority))
    revision = "1.1"
    if allowed is not None or pins is not None or any(policy.values()) or tools is not None:
        revision += "/" + hashlib.sha256(json.dumps([allowed, pins, policy], sort_keys=True).encode()).hexdigest()
    return Plugin("local-skills", revision, partial(_register, directory, allowed, pins, policy))


def adherence(history, name, expected_tools):
    """Check successful observations after activation, independently of answer quality."""
    load = "load_skill__" + name
    active = False
    position = 0
    for entry in history:
        if getattr(entry, "failure", None) or not getattr(entry, "tool", None):
            continue
        if entry.tool == load:
            active = True
        elif active and position < len(expected_tools) and entry.tool == expected_tools[position]:
            position += 1
    if not active:
        return "not_loaded"
    return "followed" if position == len(expected_tools) else "loaded_only"
