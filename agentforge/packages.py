"""Offline, version-pinned package registry and explicit project reconciliation."""
import html
import json
from pathlib import Path
import re
import shutil
import tempfile

from .cli import (
    MAX_BYTES, NAME, TARGETS, SkillError, compare, destination, immediate_entries,
    inventory, linked, manifest, unique_json_fields, validate_lock,
    validate_relative_path, write_json,
)

VERSION = re.compile(r"(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\Z")
MAX_PACKAGES = 100


def name_ok(name):
    if not isinstance(name, str) or len(name) > 64 or not NAME.fullmatch(name):
        raise SkillError(f"Invalid package name: {name!r}")
    validate_relative_path(name)


def version_ok(version):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise SkillError(f"Expected exact numeric MAJOR.MINOR.PATCH version: {version!r}")


def require_map(value):
    if not isinstance(value, dict) or len(value) > MAX_PACKAGES:
        raise SkillError("Dependencies must be a mapping of names to exact versions")
    for name, version in value.items():
        name_ok(name)
        version_ok(version)
    return value


def read_json(path, limit=MAX_BYTES):
    if linked(path) or not path.is_file() or path.stat().st_size > limit:
        raise SkillError(f"Expected a bounded, regular JSON file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_json_fields)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise SkillError(f"Invalid JSON file: {path}") from exc


def package_path(registry, name, version):
    name_ok(name)
    version_ok(version)
    root = registry.absolute()
    for path in (root, root / name, root / name / version):
        if linked(path) or not path.is_dir():
            raise SkillError(f"Missing or unsupported package directory: {path}")
    return root / name / version


def metadata(registry, name, version):
    root = package_path(registry, name, version)
    data = read_json(root / "package.json", 65536)
    if (not isinstance(data, dict) or set(data) != {"name", "version", "requires", "profile"}
            or data["name"] != name or data["version"] != version
            or data["profile"] not in ("portable", "standard")):
        raise SkillError(f"Invalid package metadata: {root}")
    require_map(data["requires"])
    return root / name, data


def resolve(registry, requests):
    """Resolve exact versions and dependencies; reject conflicts/cycles."""
    if linked(registry) or not registry.is_dir():
        raise SkillError("Registry must be an existing nonlinked directory")
    packages = {}
    active = set()

    def visit(name, version):
        name_ok(name)
        version_ok(version)
        if name in active:
            raise SkillError(f"Dependency cycle at {name}")
        if name in packages:
            if packages[name]["version"] != version:
                raise SkillError(f"Conflicting versions for {name}")
            return
        if len(packages) + len(active) >= MAX_PACKAGES:
            raise SkillError("Package selection exceeds 100 packages")
        active.add(name)
        source, data = metadata(registry, name, version)
        for dep, required in sorted(data["requires"].items()):
            visit(dep, required)
        info = manifest(source, data["profile"])
        packages[name] = {"version": version, "requires": data["requires"],
                          "profile": data["profile"], "files": info["files"]}
        active.remove(name)

    for request in requests:
        name, sep, version = request.partition("@")
        if not sep:
            raise SkillError("Use NAME@MAJOR.MINOR.PATCH")
        visit(name, version)
    return {"schema": 1, "packages": dict(sorted(packages.items()))}


def load_package_lock(path):
    data = read_json(path)
    if (not isinstance(data, dict) or set(data) != {"schema", "packages"}
            or type(data["schema"]) is not int or data["schema"] != 1
            or not isinstance(data["packages"], dict) or len(data["packages"]) > MAX_PACKAGES):
        raise SkillError("Unsupported package lock schema")
    packages = data["packages"]
    for name, entry in packages.items():
        name_ok(name)
        if (not isinstance(entry, dict) or set(entry) != {"version", "requires", "profile", "files"}
                or entry["profile"] not in ("portable", "standard")):
            raise SkillError(f"Invalid package entry: {name}")
        version_ok(entry["version"])
        require_map(entry["requires"])
        validate_lock({"schema": 1, "skills": {name: entry["files"]}})
    active, complete = set(), set()
    def check(name):
        if name in active:
            raise SkillError(f"Dependency cycle at {name}")
        if name in complete:
            return
        active.add(name)
        for dep, version in packages[name]["requires"].items():
            if dep not in packages or packages[dep]["version"] != version:
                raise SkillError(f"Missing or conflicting locked dependency: {dep}")
            check(dep)
        active.remove(name)
        complete.add(name)
    for name in packages:
        check(name)
    return packages


def package_versions(registry, name):
    name_ok(name)
    if linked(registry) or not registry.is_dir():
        raise SkillError("Registry must be an existing nonlinked directory")
    versions = []
    for path in immediate_entries(registry / name):
        if not linked(path) and path.is_dir() and VERSION.fullmatch(path.name):
            metadata(registry, name, path.name)
            versions.append(path.name)
    return sorted(versions, key=lambda v: tuple(map(int, v.split("."))))


def reconcile(registry, desired, previous, project, targets, apply=False):
    """Change only explicitly managed identical installed copies. Retain old trees."""
    if linked(registry) or not registry.is_dir():
        raise SkillError("Registry must be an existing nonlinked directory")
    project = project.absolute()
    if linked(project) or not project.is_dir():
        raise SkillError("Project must be an existing regular nonlinked directory")
    sources = {}
    for name, entry in desired.items():
        source, meta = metadata(registry, name, entry["version"])
        if (meta["requires"] != entry["requires"] or meta["profile"] != entry["profile"]
                or manifest(source, entry["profile"])["files"] != entry["files"]):
            raise SkillError(f"Registry package differs from reviewed lock: {name}")
        sources[name] = source
    plan = []
    for name in sorted(set(previous) | set(desired)):
        old, new = previous.get(name), desired.get(name)
        for target in targets:
            dest = destination(project, target, name)
            exists = dest.exists()
            if exists:
                if old is None:
                    raise SkillError(f"Refusing unmanaged installed skill: {dest}")
                if compare(old["files"], dest)["status"] != "identical":
                    raise SkillError(f"Refusing changed installed skill: {dest}")
            if new is None:
                action = "remove" if exists else "unchanged"
            elif not exists:
                action = "install"
            elif old["files"] != new["files"]:
                action = "update"
            else:
                action = "unchanged"
            plan.append((name,target,dest,action))
    report = [{"name":n,"target":t,"path":str(d),"action":a,
               "from_version":previous.get(n,{}).get("version"),
               "to_version":desired.get(n,{}).get("version")} for n,t,d,a in plan]
    changes = [(n,t,d,a) for n,t,d,a in plan if a != "unchanged"]
    if not apply or not changes:
        return {"applied": apply, "changes": report, "backup": None}
    # Stage on the project's filesystem to avoid replacing data with unchecked copies.
    transaction = Path(tempfile.mkdtemp(prefix=".agentforge-transaction-", dir=project))
    staged = transaction / "staged"
    backups = transaction / "backup"
    touched = []
    try:
        for name,target,dest,action in changes:
            if action in ("install","update"):
                stage = staged / target / name
                stage.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(sources[name],stage)
                if inventory(stage) != desired[name]["files"]:
                    raise SkillError(f"Staged package differs: {name}")
        for name,target,dest,action in changes:
            backup = backups / target / name
            stage = staged / target / name
            dest.parent.mkdir(parents=True,exist_ok=True)
            # No concurrent writers are supported; recheck before each operation.
            destination(project,target,name)
            if action in ("update","remove"):
                if compare(previous[name]["files"],dest)["status"] != "identical":
                    raise SkillError(f"Installed skill changed after preflight: {dest}")
                backup.parent.mkdir(parents=True,exist_ok=True)
                dest.rename(backup)
                touched.append(("backup",dest,backup))
            if action in ("install","update"):
                if dest.exists() or linked(dest):
                    raise SkillError(f"Destination appeared after preflight: {dest}")
                stage.rename(dest)
                touched.append(("install",dest,stage))
    except Exception as exc:
        try:
            for kind,dest,other in reversed(touched):
                if kind == "install":
                    dest.rename(other)
                else:
                    if dest.exists() or linked(dest):
                        raise SkillError(f"Cannot restore backup over new content: {dest}")
                    other.rename(dest)
        except Exception as rollback:
            raise SkillError(f"Rollback incomplete; recovery files retained at {transaction}: {rollback}") from exc
        raise SkillError(f"Apply failed; staged/recovery files retained at {transaction}: {exc}") from exc
    if not backups.exists():
        try:
            shutil.rmtree(transaction)
        except OSError:
            # Installation succeeded; report the retained temporary workspace.
            return {"applied": True, "changes": report, "backup": str(transaction)}
        return {"applied": True, "changes": report, "backup": None}
    return {"applied": True, "changes": report, "backup": str(transaction)}


def verify_packages(packages, project, targets):
    result = []
    for target in targets:
        # Validate even an empty package inventory.
        destination(project,target,"")
        for name,entry in sorted(packages.items()):
            dest = destination(project,target,name)
            result.append({"name": name, "version": entry["version"], "target": target,
                           **compare(entry["files"],dest)})
    return result


def dashboard(result, output):
    """Write a read-only offline HTML status report with escaped values."""
    def esc(value):
        return html.escape(str(value), quote=True)
    rows = "".join(
        "<tr><td>"+esc(item["name"])+"</td><td>"+esc(item["version"])+"</td><td>"
        +esc(item["target"])+"</td><td><span class='status "+esc(item["status"])+"'>"
        +esc(item["status"])+"</span></td><td>"+str(len(item["added"])+len(item["removed"])+len(item["changed"]))+"</td></tr>"
        for item in result)
    total = len(result)
    matching = sum(item["status"]=="identical" for item in result)
    doc = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AgentForge package status</title><style>
:root{color-scheme:light dark;--bg:#f4f6fa;--fg:#182235;--panel:#fff;--muted:#526177;--line:#dae0e8}
@media(prefers-color-scheme:dark){:root{--bg:#111827;--fg:#eef2f8;--panel:#1a2537;--muted:#a9b6c9;--line:#39465a}}
*{box-sizing:border-box}body{font:16px system-ui,sans-serif;margin:0;color:var(--fg);background:var(--bg)}
main{max-width:1000px;margin:auto;padding:40px 24px}h1{margin:0 0 8px;font-size:2rem}p{color:var(--muted)}
.summary{display:flex;gap:16px;flex-wrap:wrap;margin:24px 0}.metric{flex:1;min-width:130px;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:20px}
.metric strong{display:block;font-size:1.8rem;margin-top:8px}.table{overflow:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:14px 18px;border-bottom:1px solid var(--line);white-space:nowrap}
th{font-size:.85rem;color:var(--muted)}.status{font-weight:600}.identical{color:#16834b}.drift,.missing{color:#c66b13}
</style><main><h1>AgentForge</h1><p>Package integrity · offline snapshot</p>"""
    doc += f"<div class='summary'><div class='metric'>Checked entries<strong>{total}</strong></div><div class='metric'>Matching<strong>{matching}</strong></div><div class='metric'>Missing or changed<strong>{total-matching}</strong></div></div>"
    doc += "<div class='table'><table><thead><tr><th>Skill</th><th>Version</th><th>Target</th><th>Status</th><th>Differences</th></tr></thead><tbody>"+rows+"</tbody></table></div>"
    doc += "<p>Only reviewed lock entries are checked. Matching hashes do not prove that skill instructions are safe. This report does not execute or change skills.</p></main></html>"
    with output.open("xb") as handle:
        handle.write(doc.encode("utf-8"))


def add_package_parser(sub):
    package = sub.add_parser("package",help="Resolve and reconcile versioned offline packages")
    commands = package.add_subparsers(dest="package_command",required=True)
    versions = commands.add_parser("versions",help="List locally available exact versions")
    versions.add_argument("name")
    versions.add_argument("--registry",type=Path,required=True)
    resolver = commands.add_parser("resolve",help="Resolve packages into a reviewable lock")
    resolver.add_argument("requests",nargs="*")
    resolver.add_argument("--empty",action="store_true",help="Explicitly resolve an empty set")
    resolver.add_argument("--registry",type=Path,required=True)
    resolver.add_argument("--output",type=Path)
    apply = commands.add_parser("apply",help="Preview or reconcile reviewed package locks")
    apply.add_argument("lock",type=Path)
    apply.add_argument("--previous",type=Path,help="Previously applied and reviewed package lock")
    apply.add_argument("--registry",type=Path,required=True)
    apply.add_argument("--project",type=Path,default=Path.cwd())
    apply.add_argument("--target",choices=[*TARGETS,"both"],default="both")
    apply.add_argument("--apply",action="store_true",help="Explicitly write; old content retained")
    for command in ("verify","dashboard"):
        check = commands.add_parser(command,help="Verify locked packages" if command == "verify" else "Write a read-only HTML integrity dashboard")
        check.add_argument("lock",type=Path)
        check.add_argument("--project",type=Path,default=Path.cwd())
        check.add_argument("--target",choices=[*TARGETS,"both"],default="both")
        if command == "dashboard":
            check.add_argument("--output",type=Path,required=True)


def package_command(args):
    if args.package_command == "versions":
        write_json(package_versions(args.registry,args.name))
    elif args.package_command == "resolve":
        if bool(args.requests) == bool(args.empty):
            raise SkillError("Provide packages or --empty, but not both")
        write_json(resolve(args.registry,args.requests),args.output)
    elif args.package_command in ("verify","dashboard"):
        targets = list(TARGETS) if args.target == "both" else [args.target]
        result = verify_packages(load_package_lock(args.lock),args.project,targets)
        if args.package_command == "dashboard":
            dashboard(result,args.output)
        else:
            write_json(result)
        return 1 if any(item["status"] != "identical" for item in result) else 0
    else:
        desired = load_package_lock(args.lock)
        previous = load_package_lock(args.previous) if args.previous else {}
        if not desired and not previous:
            raise SkillError("Empty desired set requires a nonempty previous lock")
        targets = list(TARGETS) if args.target == "both" else [args.target]
        write_json(reconcile(args.registry,desired,previous,args.project,targets,args.apply))
    return 0
