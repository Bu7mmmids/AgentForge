"""Skill manifest parsing and source discovery."""

from __future__ import annotations

from collections.abc import Hashable
from pathlib import Path
from typing import Any, cast

from .errors import SkillError
from .filesystem import (
    MAX_BYTES,
    NAME,
    immediate_entries,
    inventory,
    linked,
    read_bounded,
    validate_relative_path,
)
from .types import ManifestInfo


def portable_fields(lines: list[str]) -> dict[str, str]:
    fields = {}
    for line in lines:
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        if not sep or key not in {"name", "description"}:
            raise SkillError("Portable mode supports only single-line name and description")
        if key in fields:
            raise SkillError(f"Duplicate frontmatter field: {key}")
        value = value.strip()
        if value.startswith(('"', "'")):
            if len(value) < 2 or value[-1] != value[0]:
                raise SkillError(f"Unclosed quote: {key}")
            value = value[1:-1]
        elif (
            value.startswith(("|", ">", "[", "{", "&", "*", "!", "#"))
            or ": " in value
            or " #" in value
        ):
            raise SkillError(f"Use a plain or quoted single-line value: {key}")
        if not value.strip():
            raise SkillError(f"Empty frontmatter field: {key}")
        fields[key] = value
    return fields


def standard_fields(text: str) -> dict[str, Any]:
    """Parse common Agent Skills frontmatter with bounded, safe YAML."""
    if len(text.encode("utf-8")) > 65536:
        raise SkillError("Standard frontmatter exceeds 64 KiB")
    try:
        import yaml
    except ImportError as exc:
        raise SkillError(
            "Standard profile requires PyYAML; install the optional yaml extra"
        ) from exc

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(
            self, node: yaml.nodes.MappingNode, deep: bool = False
        ) -> dict[Hashable, Any]:
            result: dict[Hashable, Any] = {}
            for key_node, value_node in node.value:
                key = self.construct_object(key_node, deep=deep)  # type: ignore[no-untyped-call]
                if not isinstance(key, str):
                    raise SkillError("Frontmatter mapping keys must be strings")
                if key in result:
                    raise SkillError(f"Duplicate YAML key: {key}")
                result[key] = self.construct_object(value_node, deep=deep)  # type: ignore[no-untyped-call]
            return result

    try:
        depth = 0
        for event in yaml.parse(text, Loader=UniqueLoader):
            if getattr(event, "anchor", None) or isinstance(event, yaml.events.AliasEvent):
                raise SkillError("YAML anchors and aliases are not supported")
            if isinstance(event, yaml.events.MappingStartEvent | yaml.events.SequenceStartEvent):
                depth += 1
                if depth > 8:
                    raise SkillError("YAML frontmatter nesting exceeds 8 levels")
            elif isinstance(event, yaml.events.MappingEndEvent | yaml.events.SequenceEndEvent):
                depth -= 1
        fields = yaml.load(text, Loader=UniqueLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        raise SkillError("Invalid or unsupported YAML frontmatter") from exc
    if not isinstance(fields, dict):
        raise SkillError("Expected a YAML mapping")
    allowed = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
    if fields.keys() - allowed:
        raise SkillError(
            "Unsupported standard field(s): " + ", ".join(sorted(fields.keys() - allowed))
        )
    for key in ("license", "compatibility", "allowed-tools"):
        if key in fields and (not isinstance(fields[key], str) or not fields[key].strip()):
            raise SkillError(f"{key} must be a nonempty string")
    if len(fields.get("compatibility", "")) > 500:
        raise SkillError("Compatibility must contain at most 500 characters")
    if "metadata" in fields and (
        not isinstance(fields["metadata"], dict)
        or not all(isinstance(v, str) for v in fields["metadata"].values())
    ):
        raise SkillError("Metadata must map string keys to string values")
    return fields


def manifest(root: Path, profile: str = "portable") -> ManifestInfo:
    files = inventory(root)
    if "SKILL.md" not in files:
        raise SkillError(f"Missing SKILL.md: {root}")
    try:
        raw = read_bounded(root / "SKILL.md", MAX_BYTES, "SKILL.md exceeds 10 MiB")
        lines = raw.decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise SkillError("SKILL.md must be UTF-8") from exc
    if not lines or lines[0] != "---":
        raise SkillError("Expected frontmatter at the beginning of SKILL.md")
    try:
        end = lines.index("---", 1)
    except ValueError as exc:
        raise SkillError("Unclosed frontmatter") from exc
    if profile == "portable":
        fields = portable_fields(lines[1:end])
    elif profile == "standard":
        fields = standard_fields("\n".join(lines[1:end]))
    else:
        raise SkillError(f"Unknown validation profile: {profile}")
    name = fields.get("name", "")
    if not isinstance(name, str) or len(name) > 64 or not NAME.fullmatch(name) or name != root.name:
        raise SkillError(
            "Skill name must match its directory and be lowercase kebab-case (1–64 characters)"
        )
    validate_relative_path(name)
    if (
        not isinstance(fields.get("description"), str)
        or not fields["description"].strip()
        or len(fields["description"]) > 1024
    ):
        raise SkillError("Description must contain 1–1024 characters")
    if not "\n".join(lines[end + 1 :]).strip():
        raise SkillError("Missing instruction body")
    return cast(ManifestInfo, {**fields, "files": files})


def catalog(
    sources: Path, profile: str = "portable", query: str | None = None
) -> list[dict[str, str | int]]:
    """Discover local source skills; validation is not approval or execution."""
    items = immediate_entries(sources)
    result: list[dict[str, str | int]] = []
    # Bound aggregate inspection work, not just the size of each skill.
    if len(items) > 100:
        raise SkillError("Source catalog exceeds the 100-entry inspection limit")
    for item in items:
        if linked(item) or not item.is_dir():
            continue
        try:
            info = manifest(item, profile)
        except (SkillError, OSError) as exc:
            result.append({"name": item.name, "status": "invalid", "error": str(exc)})
            continue
        if query and query.casefold() not in (info["name"] + " " + info["description"]).casefold():
            continue
        result.append(
            {
                "name": info["name"],
                "description": info["description"],
                "status": "valid",
                "files": len(info["files"]),
                "path": str(item.absolute()),
            }
        )
    return result
