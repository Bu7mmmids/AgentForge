"""Verify a wheel in a new virtual environment, without network access."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import venv
import zipfile
from email.parser import BytesParser
from pathlib import Path


def check(wheel):
    with zipfile.ZipFile(wheel) as archive:
        metadata_files = [
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        ]
        if len(metadata_files) != 1:
            raise ValueError("Expected exactly one distribution metadata file")
        metadata_file = metadata_files[0]
        metadata = BytesParser().parsebytes(archive.read(metadata_file))
        version = metadata["Version"]
        if metadata["Name"] != "agentforge-local" or metadata["License-Expression"] != "MIT":
            raise ValueError("Incorrect package identity or SPDX license")
        license_path = metadata_file.rsplit("/", 1)[0] + "/licenses/LICENSE"
        if license_path not in archive.namelist() or b"MIT License" not in archive.read(
            license_path
        ):
            raise ValueError("Missing MIT license in wheel")

    with tempfile.TemporaryDirectory(prefix="agentforge-wheel-") as temporary:
        root = Path(temporary)
        environment = root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        bin_dir = environment / ("Scripts" if os.name == "nt" else "bin")
        python = bin_dir / ("python.exe" if os.name == "nt" else "python")
        cli = bin_dir / ("agentforge.exe" if os.name == "nt" else "agentforge")
        project = root / "project"
        project.mkdir()
        source = root / "sample-skill"
        source.mkdir()
        (source / "SKILL.md").write_text(
            "---\nname: sample-skill\ndescription: Wheel smoke test\n---\nReview tests.\n",
            encoding="utf-8",
        )
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        env["PIP_NO_INDEX"] = "1"
        env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"

        def run(args, expected=0):
            process = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True)
            if process.returncode != expected:
                raise RuntimeError(
                    f"{args[0]} {args[1:]} returned {process.returncode}, expected {expected}\n"
                    f"{process.stdout}\n{process.stderr}"
                )
            return process.stdout

        run([str(python), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)])
        if run([str(cli), "--version"]).strip() != f"agentforge {version}":
            raise ValueError("CLI version does not match wheel metadata")
        run([str(cli), "validate", str(source)])
        run([str(cli), "doctor", "--project", str(project), "--json"])
        run([str(cli), "demo"])
        if any(project.iterdir()):
            raise ValueError("Onboarding commands wrote into the project")
        # Keep only reviewed source skills in the catalog; no unrelated temp directories.
        sources = root / "sources"
        sources.mkdir()
        source.rename(sources / source.name)
        source = sources / source.name
        catalog = json.loads(
            run([str(cli), "catalog", "--source", str(sources), "--query", "sample"])
        )
        if [item["name"] for item in catalog] != ["sample-skill"]:
            raise ValueError("Catalog search did not find approved sample")
        if json.loads(run([str(cli), "list", "--project", str(project)])) != {
            "codex": [],
            "claude": [],
        }:
            raise ValueError("Expected empty project skill lists")
        run([str(cli), "install", str(source), "--project", str(project), "--apply"])
        installed_list = json.loads(run([str(cli), "list", "--project", str(project)]))
        if any(
            [entry["name"] for entry in items if entry["status"] == "present"] != ["sample-skill"]
            for items in installed_list.values()
        ):
            raise ValueError("Installed skill was not listed for both targets")
        lock = root / "skills.lock.json"
        run([str(cli), "lock", str(source), "--output", str(lock)])
        run([str(cli), "verify-lock", str(lock), "--project", str(project)])
        restored = root / "restored"
        restored.mkdir()
        run(
            [str(cli), "sync-lock", str(lock), "--source", str(sources), "--project", str(restored)]
        )
        if any(restored.iterdir()):
            raise ValueError("Sync preview wrote to the project")
        run(
            [
                str(cli),
                "sync-lock",
                str(lock),
                "--source",
                str(sources),
                "--project",
                str(restored),
                "--apply",
            ]
        )
        run([str(cli), "verify-lock", str(lock), "--project", str(restored), "--strict"])
        installed = project / ".claude/skills/sample-skill/SKILL.md"
        installed.write_text("Changed content", encoding="utf-8")
        run([str(cli), "verify-lock", str(lock), "--project", str(project)], expected=1)
        registry = root / "registry"
        package = registry / "sample-skill" / "1.0.0"
        package.mkdir(parents=True)
        shutil.copytree(source, package / "sample-skill")
        (package / "package.json").write_text(
            json.dumps(
                {"name": "sample-skill", "version": "1.0.0", "requires": {}, "profile": "portable"}
            ),
            encoding="utf-8",
        )
        bundle = root / "bundle.json"
        run([str(cli), "registry", "pack", "--registry", str(registry), "--output", str(bundle)])
        listing = json.loads(run([str(cli), "registry", "inspect", str(bundle)]))
        if len(listing) != 1 or listing[0]["name"] != "sample-skill":
            raise ValueError("Registry bundle inspect did not find sample")
        unpacked = root / "downloaded-registry"
        run([str(cli), "registry", "unpack", str(bundle), "--output", str(unpacked)])
        if unpacked.exists():
            raise ValueError("Registry preview wrote files")
        run([str(cli), "registry", "unpack", str(bundle), "--output", str(unpacked), "--apply"])
        registry = unpacked
        run([str(cli), "gui", "--help"])
        package_lock = root / "packages.json"
        consumer = root / "package-consumer"
        consumer.mkdir()
        run(
            [
                str(cli),
                "package",
                "resolve",
                "sample-skill@1.0.0",
                "--registry",
                str(registry),
                "--output",
                str(package_lock),
            ]
        )
        run(
            [
                str(cli),
                "package",
                "apply",
                str(package_lock),
                "--registry",
                str(registry),
                "--project",
                str(consumer),
            ]
        )
        if any(consumer.iterdir()):
            raise ValueError("Package preview wrote to the project")
        run(
            [
                str(cli),
                "package",
                "apply",
                str(package_lock),
                "--registry",
                str(registry),
                "--project",
                str(consumer),
                "--apply",
            ]
        )
        run([str(cli), "package", "verify", str(package_lock), "--project", str(consumer)])
        report = root / "status.html"
        run(
            [
                str(cli),
                "package",
                "dashboard",
                str(package_lock),
                "--project",
                str(consumer),
                "--output",
                str(report),
            ]
        )
        if "identical" not in report.read_text(encoding="utf-8"):
            raise ValueError("Package dashboard missing verified status")
        print(
            f"AgentForge {version}: wheel metadata, clean installation, entry point, catalog, registry bundle, package resolution, install, dashboard, batch restore and drift smoke test passed."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    check(args.wheel.resolve(strict=True))
