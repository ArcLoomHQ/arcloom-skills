"""Expose local Agent Skills as discoverable, on-demand instruction loaders."""

import hashlib
import re
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Mapping, TextIO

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

    def load(self, arguments: Mapping[str, object], invocation: ToolInvocation) -> Mapping[str, object]:
        try:
            with self.path.open(encoding="utf-8-sig") as stream:
                metadata = read_metadata(stream)
                if metadata.get("name") != self.name or metadata.get("description") != self.description:
                    raise ToolFailure("skill_catalog_changed")
                instructions = stream.read().strip()
        except (OSError, ValueError, yaml.YAMLError) as error:
            raise ToolFailure("skill_unreadable") from error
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
        skills.append(Skill(name, description, path))
    return skills


def _register(directory: Path, ctx: PluginContext) -> None:
    for skill in discover(directory):
        spec = ToolSpec(f"load_skill__{skill.name}", f"Load task instructions. {skill.description}", ())
        ctx.add_tool(Tool(spec, "skill-loader@1", skill.load))


def local_skills(directory: Path) -> Plugin:
    return Plugin("local-skills", "1.0", partial(_register, directory))
