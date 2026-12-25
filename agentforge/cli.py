"""Inspect, validate, compare and explicitly install portable agent skills."""
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from . import __version__

TARGETS = {"codex": ".agents/skills", "claude": ".claude/skills"}
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MAX_BYTES = 10 * 1024 * 1024


class SkillError(Exception):
    pass


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise SkillError(f"Not a regular skill directory: {root}")
    result = {}
    total = 0
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            raise SkillError(f"Symbolic links are not supported: {item}")
        if item.is_dir():
            continue
        if not item.is_file():
            raise SkillError(f"Not a regular file: {item}")
        total += item.stat().st_size
        if total > MAX_BYTES:
            raise SkillError("Skill exceeds the 10 MiB inspection limit")
        result[item.relative_to(root).as_posix()] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def portable_fields(lines):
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
        elif value.startswith(("|", ">", "[", "{", "&", "*", "!", "#")) or ": " in value or " #" in value:
            raise SkillError(f"Use a plain or quoted single-line value: {key}")
        if not value.strip():
            raise SkillError(f"Empty frontmatter field: {key}")
        fields[key] = value
    return fields

def standard_fields(text):
    """Parse common Agent Skills frontmatter with bounded, safe YAML."""
    if len(text.encode("utf-8")) > 65536:
        raise SkillError("Standard frontmatter exceeds 64 KiB")
    try:
        import yaml
    except ImportError as exc:
        raise SkillError("Standard profile requires PyYAML; install the optional yaml extra") from exc

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            result = {}
            for key_node, value_node in node.value:
                key = self.construct_object(key_node, deep=deep)
                if not isinstance(key, str):
                    raise SkillError("Frontmatter mapping keys must be strings")
                if key in result:
                    raise SkillError(f"Duplicate YAML key: {key}")
                result[key] = self.construct_object(value_node, deep=deep)
            return result

    try:
        depth = 0
        for event in yaml.parse(text, Loader=UniqueLoader):
            if getattr(event, "anchor", None) or isinstance(event, yaml.events.AliasEvent):
                raise SkillError("YAML anchors and aliases are not supported")
            if isinstance(event, (yaml.events.MappingStartEvent, yaml.events.SequenceStartEvent)):
                depth += 1
                if depth > 8:
                    raise SkillError("YAML frontmatter nesting exceeds 8 levels")
            elif isinstance(event, (yaml.events.MappingEndEvent, yaml.events.SequenceEndEvent)):
                depth -= 1
        fields = yaml.load(text, Loader=UniqueLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        raise SkillError("Invalid or unsupported YAML frontmatter") from exc
    if not isinstance(fields, dict):
        raise SkillError("Expected a YAML mapping")
    allowed = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
    if fields.keys() - allowed:
        raise SkillError("Unsupported standard field(s): " + ", ".join(sorted(fields.keys() - allowed)))
    for key in ("license", "compatibility", "allowed-tools"):
        if key in fields and (not isinstance(fields[key], str) or not fields[key].strip()):
            raise SkillError(f"{key} must be a nonempty string")
    if len(fields.get("compatibility", "")) > 500:
        raise SkillError("Compatibility must contain at most 500 characters")
    if "metadata" in fields and (not isinstance(fields["metadata"], dict)
                                  or not all(isinstance(v, str) for v in fields["metadata"].values())):
        raise SkillError("Metadata must map string keys to string values")
    return fields


def manifest(root, profile="portable"):
    files = inventory(root)
    if "SKILL.md" not in files:
        raise SkillError(f"Missing SKILL.md: {root}")
    try:
        lines = (root / "SKILL.md").read_text(encoding="utf-8").splitlines()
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
        raise SkillError("Skill name must match its directory and be lowercase kebab-case (1–64 characters)")
    if not isinstance(fields.get("description"), str) or not fields["description"].strip() or len(fields["description"]) > 1024:
        raise SkillError("Description must contain 1–1024 characters")
    if not "\n".join(lines[end + 1:]).strip():
        raise SkillError("Missing instruction body")
    return {**fields, "files": files}


def destination(project, target, name):
    project = project.absolute()
    if not project.is_dir() or project.is_symlink():
        raise SkillError(f"Project must be an existing regular directory: {project}")
    current = project
    for part in (*TARGETS[target].split("/"), name):
        current = current / part
        if current.is_symlink():
            raise SkillError(f"Refusing linked destination: {current}")
        if current.exists() and not current.is_dir():
            raise SkillError(f"Destination component is not a directory: {current}")
    return current


def compare(source, dest):
    if not dest.exists():
        return {"status": "missing", "added": sorted(source), "removed": [], "changed": []}
    installed = inventory(dest)
    added = sorted(source.keys() - installed.keys())
    removed = sorted(installed.keys() - source.keys())
    changed = sorted(k for k in source.keys() & installed.keys() if source[k] != installed[k])
    return {"status": "drift" if added or removed or changed else "identical",
            "added": added, "removed": removed, "changed": changed}


def install(source, project, targets, apply=False, profile="portable"):
    info = manifest(source, profile)
    plan = []
    for target in targets:
        dest = destination(project, target, info["name"])
        diff = compare(info["files"], dest)
        if diff["status"] == "drift":
            raise SkillError(f"Existing skill differs; no overwrite: {dest}")
        plan.append((dest, diff["status"]))
    if apply:
        for dest, status in plan:
            if status == "missing":
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.mkdir(exist_ok=False)
                try:
                    shutil.copytree(source, dest, dirs_exist_ok=True)
                    if inventory(dest) != info["files"]:
                        raise SkillError("Copied contents differ from inspected files")
                except Exception:
                    shutil.rmtree(dest)
                    raise
    return [{"destination": str(dest), "status": ("installed" if apply else "would-install")
             if status == "missing" else "unchanged"} for dest, status in plan]


def build_lock(sources, profile="portable"):
    skills = {}
    for source in sources:
        info = manifest(source, profile)
        if info["name"] in skills:
            raise SkillError(f"Duplicate skill: {info['name']}")
        skills[info["name"]] = info["files"]
    if not skills:
        raise SkillError("At least one skill is required")
    return {"schema": 1, "skills": skills}


def unique_json_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SkillError(f"Duplicate lock field: {key}")
        result[key] = value
    return result


def load_lock(path):
    if path.stat().st_size > MAX_BYTES:
        raise SkillError("Lockfile exceeds 10 MiB")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_json_fields)
    except (UnicodeError, ValueError) as exc:
        raise SkillError("Invalid UTF-8 JSON lockfile") from exc
    if not isinstance(data, dict) or set(data) != {"schema", "skills"} or type(data["schema"]) is not int or data["schema"] != 1:
        raise SkillError("Unsupported lockfile schema")
    skills = data["skills"]
    if not isinstance(skills, dict) or not skills:
        raise SkillError("Expected a nonempty skills mapping")
    for name, files in skills.items():
        if len(name) > 64 or not NAME.fullmatch(name):
            raise SkillError(f"Invalid locked skill name: {name}")
        if not isinstance(files, dict) or "SKILL.md" not in files:
            raise SkillError(f"Missing locked manifest: {name}")
        for rel, digest in files.items():
            if ("\\" in rel or ":" in rel or any(part in {"", ".", ".."} for part in rel.split("/"))
                    or any(ord(c) < 32 for c in rel)):
                raise SkillError(f"Invalid locked relative path: {rel}")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise SkillError(f"Invalid SHA-256 digest: {rel}")
    return data


def verify_lock(data, project, targets):
    return {target: {name: compare(files, destination(project, target, name))
                     for name, files in sorted(data["skills"].items())}
            for target in targets}


def main(argv=None):
    p = argparse.ArgumentParser(prog="agentforge", description=__doc__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    for action in ("validate", "inspect", "install", "diff"):
        cmd = sub.add_parser(action)
        cmd.add_argument("skill", type=Path)
        cmd.add_argument("--profile", choices=["portable", "standard"], default="portable")
        if action in {"install", "diff"}:
            cmd.add_argument("--project", type=Path, default=Path.cwd())
            cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
        if action == "install":
            cmd.add_argument("--apply", action="store_true", help="Write files (default: preview only)")
    lock_cmd = sub.add_parser("lock", help="Print a deterministic JSON skill lockfile")
    lock_cmd.add_argument("skills", type=Path, nargs="+")
    lock_cmd.add_argument("--profile", choices=["portable", "standard"], default="portable")
    verify_cmd = sub.add_parser("verify-lock", help="Check installed skills against a lockfile")
    verify_cmd.add_argument("lockfile", type=Path)
    verify_cmd.add_argument("--project", type=Path, default=Path.cwd())
    verify_cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    args = p.parse_args(argv)
    try:
        if args.command == "lock":
            print(json.dumps(build_lock(args.skills, args.profile), indent=2, sort_keys=True))
            return 0
        if args.command == "verify-lock":
            targets = list(TARGETS) if args.target == "both" else [args.target]
            result = verify_lock(load_lock(args.lockfile), args.project, targets)
            print(json.dumps(result, indent=2))
            return 1 if any(item["status"] != "identical" for target in result.values() for item in target.values()) else 0
        info = manifest(args.skill, args.profile)
        if args.command == "validate":
            print(f"Valid {args.profile} skill: {info['name']} ({len(info['files'])} files)")
            return 0
        if args.command == "inspect":
            print(json.dumps(info, indent=2))
            return 0
        targets = list(TARGETS) if args.target == "both" else [args.target]
        if args.command == "install":
            print(json.dumps(install(args.skill, args.project, targets, args.apply, args.profile), indent=2))
            return 0
        result = {target: compare(info["files"], destination(args.project, target, info["name"]))
                  for target in targets}
        print(json.dumps(result, indent=2))
        return 1 if any(v["status"] != "identical" for v in result.values()) else 0
    except (SkillError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
