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

    def load(self, arguments: Mapping[str, object], invocation: ToolInvocation) -> Mapping[str, object]:
        try:
            with self.path.open(encoding="utf-8-sig") as stream:
                metadata = read_metadata(stream)
                if metadata.get("name") != self.name or metadata.get("description") != self.description:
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
        with path.open(encoding="utf-8-sig") as stream:
            metadata = read_metadata(stream)
        name, description = metadata.get("name"), metadata.get("description")
        if name != path.parent.name or len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError(f"Invalid skill name in {path}")
        if not isinstance(description, str) or not description.strip() or len(description) > 1024:
            raise ValueError(f"Invalid skill description in {path}")
        needs = metadata.get("requires-tools", [])
        if not isinstance(needs, list) or any(not isinstance(key, str) or not key for key in needs):
            raise ValueError(f"Invalid tool requirements in {path}")
        if not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError("Skill outside its root")
        skills.append(Skill(name, description, path, tuple(needs)))
    return skills


def _register(directory, approved, pins, ctx):
    for candidate in discover(directory):
        if approved is not None and candidate.name not in approved:
            continue
        if pins is not None and candidate.name not in pins:
            continue
        skill = Skill(candidate.name, candidate.description, candidate.path, candidate.requires,
                      pins.get(candidate.name) if pins is not None else None)
        spec = ToolSpec(f"load_skill__{skill.name}", f"Load task instructions. {skill.description}", ())
        ctx.add_tool(Tool(spec, "skill-loader@1" + ("/" + skill.revision if skill.revision else ""),
                          skill.load, effect="read", parallel_safe=True))
        if skill.requires:
            from dataclasses import replace
            from arcloom.services import Extension
            def filter_specs(view, item=skill, loader=spec.name):
                visible = {tool.name for tool in view.tools}
                if set(item.requires) <= visible:
                    return view
                return replace(view, tools=tuple(t for t in view.tools if t.name != loader))
            ctx.add_extension(Extension("skill-requires/" + skill.name, before_model=filter_specs))


def local_skills(directory: Path, *, approved=None, pins=None) -> Plugin:
    """Optionally select explicit names and pin the SHA-256 of each approved skill body."""
    import json
    if isinstance(approved, str):
        raise TypeError("Expected a collection of approved skills")
    allowed = None if approved is None else tuple(sorted(approved))
    pins = None if pins is None else dict(pins)
    if pins is not None and not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in pins.values()):
        raise ValueError("Expected SHA-256 pins")
    revision = "1.0"
    if allowed is not None or pins is not None:
        revision += "/" + hashlib.sha256(json.dumps([allowed,pins], sort_keys=True).encode()).hexdigest()
    return Plugin("local-skills", revision, partial(_register, directory, allowed, pins))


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
