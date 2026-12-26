"""Inspect, validate, compare and explicitly install portable agent skills."""
import argparse
import hashlib
import json
import re
import shutil
import stat
import sys
import unicodedata
from pathlib import Path
from . import __version__

TARGETS = {"codex": ".agents/skills", "claude": ".claude/skills"}
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MAX_BYTES = 10 * 1024 * 1024
MAX_ENTRIES = 10000
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])\Z", re.IGNORECASE)


class SkillError(Exception):
    pass


def linked(path):
    """Reject symbolic links and Windows reparse points without following them."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def validate_relative_path(rel):
    parts = rel.split("/")
    if len(rel) > 1024 or len(parts) > 64:
        raise SkillError("Relative path exceeds the 1,024-character or 64-component limit")
    for part in parts:
        if (part in {"", ".", ".."} or part.endswith((" ", "."))
                or any(c in '<>:"\\|?*' or ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in part)
                or RESERVED.fullmatch(part.split(".")[0].rstrip(" "))):
            raise SkillError(f"Nonportable relative path: {rel!r}")
        if len(part.encode("utf-16-le")) // 2 > 255:
            raise SkillError("Path component exceeds 255 UTF-16 code units")
    return parts


def register_path(parts, seen):
    """Detect case/normalization collisions at every path component."""
    for length in range(1, len(parts) + 1):
        actual = "/".join(parts[:length])
        key = unicodedata.normalize("NFC", actual).casefold()
        if key in seen and seen[key] != actual:
            raise SkillError(f"Potential cross-platform path collision: {actual!r} and {seen[key]!r}")
        seen[key] = actual


def inventory(root):
    if linked(root) or not root.is_dir():
        raise SkillError(f"Not a regular skill directory: {root}")
    result, seen = {}, {}
    total = count = 0
    # Check each directory before descent, including Windows junctions.
    stack = [root]
    while stack:
        directory = stack.pop()
        for item in directory.iterdir():
            count += 1
            if count > MAX_ENTRIES:
                raise SkillError("Skill exceeds the 10,000-entry inspection limit")
            if linked(item):
                raise SkillError(f"Symbolic links and reparse points are not supported: {item}")
            rel = item.relative_to(root).as_posix()
            register_path(validate_relative_path(rel), seen)
            if item.is_dir():
                stack.append(item)
                continue
            if not item.is_file():
                raise SkillError(f"Not a regular file: {item}")
            total += item.stat().st_size
            if total > MAX_BYTES:
                raise SkillError("Skill exceeds the 10 MiB inspection limit")
            result[rel] = hashlib.sha256(item.read_bytes()).hexdigest()
    return dict(sorted(result.items()))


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
    validate_relative_path(name)
    if not isinstance(fields.get("description"), str) or not fields["description"].strip() or len(fields["description"]) > 1024:
        raise SkillError("Description must contain 1–1024 characters")
    if not "\n".join(lines[end + 1:]).strip():
        raise SkillError("Missing instruction body")
    return {**fields, "files": files}


def destination(project, target, name):
    project = project.absolute()
    if not project.is_dir() or linked(project):
        raise SkillError(f"Project must be an existing regular directory: {project}")
    current = project
    for part in (*TARGETS[target].split("/"), name):
        current = current / part
        if linked(current):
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


def immediate_entries(root):
    """Enumerate a bounded directory without following linked entries."""
    if linked(root) or not root.is_dir():
        raise SkillError(f"Expected an existing regular directory: {root}")
    entries = []
    for item in root.iterdir():
        if len(entries) >= MAX_ENTRIES:
            raise SkillError("Directory exceeds the 10,000-entry listing limit")
        entries.append(item)
    return sorted(entries, key=lambda item: item.name)


def list_installed(project, targets):
    """List installed project-local directories without inspecting skill contents."""
    result = {}
    for target in targets:
        root = destination(project, target, "").absolute()
        result[target] = []
        if not root.exists():
            continue
        for item in immediate_entries(root):
            if linked(item):
                status = "unsupported-link"
            elif not item.is_dir():
                status = "unsupported-entry"
            else:
                try:
                    if len(item.name) > 64 or not NAME.fullmatch(item.name):
                        raise SkillError("Unsupported skill name")
                    validate_relative_path(item.name)
                except SkillError:
                    status = "unsupported-name"
                else:
                    status = ("missing-or-unsupported-manifest"
                              if linked(item / "SKILL.md") or not (item / "SKILL.md").is_file()
                              else "present")
            result[target].append({"name": item.name, "path": str(item), "status": status})
    return result


def catalog(sources, profile="portable", query=None):
    """Discover local source skills; validation is not approval or execution."""
    items = immediate_entries(sources)
    result = []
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
        result.append({"name": info["name"], "description": info["description"],
                       "status": "valid", "files": len(info["files"]), "path": str(item.absolute())})
    return result


def build_lock(sources, profile="portable"):
    skills = {}
    for source in sources:
        info = manifest(source, profile)
        if info["name"] in skills:
            raise SkillError(f"Duplicate skill: {info['name']}")
        skills[info["name"]] = info["files"]
    if not skills:
        raise SkillError("At least one skill is required")
    lock = {"schema": 1, "skills": skills}
    # Count the worst-case line endings used by the CLI on Windows.
    serialized = json.dumps(lock, indent=2, sort_keys=True).replace("\n", "\r\n") + "\r\n"
    if len(serialized.encode("utf-8")) > MAX_BYTES:
        raise SkillError("Generated lockfile would exceed the 10 MiB size limit")
    return lock


def unique_json_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SkillError(f"Duplicate lock field: {key}")
        result[key] = value
    return result


def load_lock(path):
    if linked(path) or not path.is_file():
        raise SkillError("Lockfile must be an existing, regular, nonlinked file")
    if path.stat().st_size > MAX_BYTES:
        raise SkillError("Lockfile exceeds 10 MiB")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_json_fields)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise SkillError("Invalid UTF-8 JSON lockfile") from exc
    return validate_lock(data)


def validate_lock(data):
    if not isinstance(data, dict) or set(data) != {"schema", "skills"} or type(data["schema"]) is not int or data["schema"] != 1:
        raise SkillError("Unsupported lockfile schema")
    skills = data["skills"]
    if not isinstance(skills, dict) or not skills:
        raise SkillError("Expected a nonempty skills mapping")
    for name, files in skills.items():
        if len(name) > 64 or not NAME.fullmatch(name):
            raise SkillError(f"Invalid locked skill name: {name}")
        validate_relative_path(name)
        if not isinstance(files, dict) or "SKILL.md" not in files:
            raise SkillError(f"Missing locked manifest: {name}")
        if len(files) > MAX_ENTRIES:
            raise SkillError("Locked skill exceeds the maximum entry count")
        seen = {}
        for rel, digest in files.items():
            parts = validate_relative_path(rel)
            register_path(parts, seen)
            if any("/".join(parts[:length]) in files for length in range(1, len(parts))):
                raise SkillError(f"Lockfile path has a file as a parent: {rel!r}")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise SkillError(f"Invalid SHA-256 digest: {rel}")
    return data


def verify_lock(data, project, targets, strict=False):
    result = {}
    for target in targets:
        expected = data["skills"]
        entries = {name: compare(files, destination(project, target, name))
                   for name, files in sorted(expected.items())}
        if strict:
            # destination() validates every existing component without following links.
            root = destination(project, target, next(iter(expected))).parent
            if root.exists():
                for item in sorted(root.iterdir(), key=lambda p: p.name):
                    if item.name not in expected:
                        # Never enumerate, hash, or execute an unlisted entry.
                        entries[item.name] = {"status": "unlisted", "added": [],
                                              "removed": [], "changed": []}
        result[target] = entries
    return result


def sync_lock(data, sources, project, targets, apply=False):
    """Preview or restore an approved inventory from local skill source folders."""
    if linked(sources) or not sources.is_dir():
        raise SkillError("Source root must be an existing, regular, nonlinked directory")
    plan = []
    # Complete the source and destination preflight before any project writes.
    for name, files in sorted(data["skills"].items()):
        source = sources / name
        if inventory(source) != files:
            raise SkillError(f"Local source differs from the approved inventory: {name}")
        for target in targets:
            dest = destination(project, target, name)
            status = compare(files, dest)["status"]
            if status == "drift":
                raise SkillError(f"Existing skill differs; no overwrite: {dest}")
            plan.append((name, target, source, dest, files, status))
    if apply:
        created = []
        try:
            for name, target, source, dest, files, status in plan:
                if status == "missing":
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.mkdir(exist_ok=False)
                    created.append(dest)
                    shutil.copytree(source, dest, dirs_exist_ok=True)
                    if inventory(dest) != files:
                        raise SkillError(f"Copied contents differ from the approved inventory: {name}")
        except Exception:
            # Only remove skill directories created by this invocation.
            # Parent layout directories may remain; existing skills are never removed.
            for dest in reversed(created):
                shutil.rmtree(dest)
            raise
    return [{"skill": name, "target": target, "destination": str(dest),
             "status": ("installed" if apply else "would-install") if status == "missing" else "unchanged"}
            for name, target, source, dest, files, status in plan]


def write_json(data, output=None):
    serialized = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if len(serialized.replace("\n", "\r\n").encode("utf-8")) > MAX_BYTES:
        raise SkillError("Generated JSON exceeds the 10 MiB size limit")
    if output is None:
        print(serialized, end="")
        return
    # Exclusive creation; never truncate an existing file or link.
    handle = output.open("xb")
    try:
        with handle:
            handle.write(serialized.encode("utf-8"))
    except OSError:
        output.unlink()
        raise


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
    list_cmd = sub.add_parser("list", help="List installed project-local skill directories")
    list_cmd.add_argument("--project", type=Path, default=Path.cwd())
    list_cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    catalog_cmd = sub.add_parser("catalog", help="Discover and validate local source skills")
    catalog_cmd.add_argument("--source", type=Path, required=True)
    catalog_cmd.add_argument("--profile", choices=["portable", "standard"], default="portable")
    catalog_cmd.add_argument("--query", help="Filter valid items by name or description")
    lock_cmd = sub.add_parser("lock", help="Print a deterministic JSON skill lockfile")
    lock_cmd.add_argument("skills", type=Path, nargs="+")
    lock_cmd.add_argument("--profile", choices=["portable", "standard"], default="portable")
    lock_cmd.add_argument("--output", type=Path, help="Create a UTF-8 lockfile; never replace an existing file")
    verify_cmd = sub.add_parser("verify-lock", help="Check installed skills against a lockfile")
    verify_cmd.add_argument("lockfile", type=Path)
    verify_cmd.add_argument("--project", type=Path, default=Path.cwd())
    verify_cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    verify_cmd.add_argument("--strict", action="store_true", help="Reject any unlisted entry in selected project skill roots")
    sync_cmd = sub.add_parser("sync-lock", help="Restore approved skills from a local source directory")
    sync_cmd.add_argument("lockfile", type=Path)
    sync_cmd.add_argument("--source", type=Path, required=True, help="Folder containing the locked skill subdirectories")
    sync_cmd.add_argument("--project", type=Path, default=Path.cwd())
    sync_cmd.add_argument("--target", choices=[*TARGETS, "both"], default="both")
    sync_cmd.add_argument("--apply", action="store_true", help="Write files (default: preview only)")
    from .packages import add_package_parser
    add_package_parser(sub)
    from .registry import add_registry_parser
    add_registry_parser(sub)
    sub.add_parser("gui", help="Open the local interactive package manager (Tk required)")
    args = p.parse_args(argv)
    try:
        if args.command == "gui":
            from .gui import launch
            return launch()
        if args.command == "registry":
            from .registry import registry_command
            return registry_command(args)
        if args.command == "list":
            targets = list(TARGETS) if args.target == "both" else [args.target]
            print(json.dumps(list_installed(args.project, targets), indent=2))
            return 0
        if args.command == "catalog":
            result = catalog(args.source, args.profile, args.query)
            print(json.dumps(result, indent=2))
            return 1 if any(item["status"] == "invalid" for item in result) else 0
        if args.command == "lock":
            write_json(build_lock(args.skills, args.profile), args.output)
            return 0
        if args.command == "package":
            from .packages import package_command
            return package_command(args)
        if args.command == "verify-lock":
            targets = list(TARGETS) if args.target == "both" else [args.target]
            result = verify_lock(load_lock(args.lockfile), args.project, targets, strict=args.strict)
            print(json.dumps(result, indent=2))
            return 1 if any(item["status"] != "identical" for target in result.values() for item in target.values()) else 0
        if args.command == "sync-lock":
            targets = list(TARGETS) if args.target == "both" else [args.target]
            result = sync_lock(load_lock(args.lockfile), args.source, args.project, targets, args.apply)
            print(json.dumps(result, indent=2))
            return 0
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
