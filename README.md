# AgentForge

A local-first package manager for reviewing, sharing and reconciling portable agent skills across Codex and Claude Code.

AgentForge helps maintainers inspect what a skill contains, preview changes, copy an approved skill into both project layouts, and detect drift without executing skill scripts or overwriting existing content.

## Install

Python 3.10+; no runtime dependencies or API keys for the portable profile. Download the current wheel and SHA256SUMS.txt from the [release page](https://github.com/Bu7mmmids/AgentForge/releases/latest). Compare its SHA-256 against the release checksum before installing. For the 0.7.0 wheel, in an active virtual environment:

```sh
python -m pip install --no-deps ./agentforge_local-0.7.0-py3-none-any.whl
agentforge --version
```

From a matching source checkout, use `python -m pip install -e .`. See [the cross-platform trial](docs/TRIAL.md) for precise checksum and setup steps.

## First run (no existing project needed)

After installing the wheel, run:

```sh
agentforge doctor
agentforge demo
```

The doctor checks project layout and optional modules without writing files.
The demo creates its own temporary project, previews, installs, verifies, detects
a deliberate change, and cleans up. It never runs skill instructions or contacts
the network. See the [quick start and troubleshooting guide](docs/QUICKSTART.md).

## Choose your workflow

| Workflow | Start here |
| --- | --- |
| Browse eight example skills and obtain a pinned registry bundle | [Registry catalog](registry/README.md) |
| Resolve and apply reviewed packages | [Package guide](docs/PACKAGES.md) |
| Use a graphical desktop to preview and apply changes | [Desktop guide](docs/DESKTOP.md) |
| See actual sample output and a workflow diagram | [Demo](docs/DEMO.md) |
| Verify project skills automatically in CI | [CI guide](docs/CI.md) |

## Quick start

For a disposable, cross-platform example that tests preview, restore, and drift detection without touching your projects, see the [trial guide](docs/TRIAL.md).

From a checkout of the repository (or its source archive):

```sh
python -m agentforge validate skills/release-check
python -m agentforge inspect skills/release-check
python -m agentforge install skills/release-check --project .
# Review the planned paths, then explicitly apply:
python -m agentforge install skills/release-check --project . --apply
python -m agentforge diff skills/release-check --project .
```

The source-tree commands above require no package installation. Installed CLI users can substitute `agentforge` for `python -m agentforge`.

Use `--target codex` or `--target claude` for one agent. Default: both.

| Agent | Project-level directory |
| --- | --- |
| Codex | `.agents/skills/<name>/` |
| Claude Code | `.claude/skills/<name>/` |

Restart or open a new agent session in the project after installation.

## Commands

- **validate**: check a portable SKILL.md and its file tree.
- **inspect**: print skill metadata and per-file SHA-256 hashes.
- **install**: preview by default; `--apply` copies only missing skills. Identical copies are left alone; conflicting ones are rejected.
- **diff**: report missing, changed or extra files in the installed copies. Exit 0 for identical, 1 for drift/missing, 2 for errors. In the output, added means source-only; removed means installed-only.

## Discover and manage local skills (v0.4.0)

Use these commands in v0.4.0 or newer:

```sh
agentforge catalog --source skills
agentforge catalog --source skills --query release
agentforge list --project . --target both
```

The catalog scans immediate source directories, validating each skill with the selected profile. It never follows linked entries, never runs scripts, ignores non-directory and linked entries, and reports invalid directories even when a search filter is used. It is limited to 100 immediate entries. Exit 1 means at least one source directory could not be validated; exit 2 means a command error. A valid catalog entry is not an approval. Inspect and review it before installing by path or locking it.

The list command reports immediate installed entries and whether a regular manifest is present without reading skill contents. It does not attest to validity, integrity, or agent enablement; run `verify-lock` for integrity. Both lists are read-only and assume no concurrent filesystem changes.

For a versioned local package registry, exact dependency resolution, reviewed updates/removals and a read-only HTML status dashboard, see the [package manager guide](docs/PACKAGES.md). Version ranges, cryptographic package signatures and a full registry hosting service are not implemented. v0.5 adds an explicit pinned GitHub registry bundle and a local graphical interface.

## Reproducible skill inventories

Generate a deterministic SHA-256 inventory for one or more reviewed skill folders and commit the JSON alongside your project. On another machine or in CI, verify the installed copies without executing the skills.

```sh
python -m agentforge lock skills/release-check skills/issue-triage > skills.lock.json
python -m agentforge verify-lock skills.lock.json --project . --target both
```

In v0.4.0 or its matching development checkout, use `agentforge lock skills/release-check skills/issue-triage --output skills.lock.json` to create UTF-8 JSON directly, avoiding shell-specific output encoding. The file must not already exist; review and deliberately move or rename an old lock before replacing it. Write lockfiles outside the inventoried skill folders. The existing stdout mode is unchanged.

Install all locked skills first using the normal preview and apply commands, or restore the reviewed set with `sync-lock` as shown below. The lockfile only records contents; it does not install, download or authorize anything. Verification exits 0 when all requested skills match, 1 for missing or changed files, and 2 for malformed lockfiles or other errors. By default, unlisted skill folders are not considered. Use `agentforge verify-lock skills.lock.json --strict` to reject every additional immediate entry in the selected project skill roots, including loose files, folders and symbolic links. This mode is useful when all project skills must be explicitly approved; user-level skill directories are outside its scope. Review the lockfile and source provenance before trusting it.

## Restore an approved skill set (v0.3.0)

This command requires v0.3.0 or later. A team can maintain reviewed source skill folders alongside its lockfile. Restore every locked skill in one command instead of installing each individually:

```sh
agentforge sync-lock skills.lock.json --source skills --project .
# After reviewing the plan:
agentforge sync-lock skills.lock.json --source skills --project . --apply
agentforge verify-lock skills.lock.json --project . --strict
```

`--source` is an existing local directory containing one subdirectory per locked skill name; no downloads occur. The batch preflights every source hash and destination before any writes. Conflicting installed copies are rejected. An apply failure attempts to remove only skill directories created during that invocation; empty parent layout directories may remain. Never run concurrent changes against the same source or destination.

The lockfile must itself be reviewed and trusted. Sync verifies hashes, not manifest syntax or safety, so an approved lock with standard YAML skills can be restored without installing the optional parser. Create the lock with the appropriate validation profile first. Unlisted source folders and empty directories are not covered by the inventory; use strict verification to reject additional entries in selected installed skill roots.

## GitHub Actions integration

Use the included composite action to verify approved skill inventories in a consumer repository without executing skill scripts. See the [CI integration guide](docs/CI.md) for setup, a workflow example, and limitations.

## Portable profile

This preview intentionally supports a restricted frontmatter profile: only single-line name and description fields, UTF-8, lowercase kebab-case skill names matching the directory, a nonempty body, no symbolic links or Windows reparse points, a 10 MiB total file limit and 10,000 inspected entries per skill. Both profiles reject nonportable names and case/Unicode-normalization collisions. Relative paths are limited to 64 components and 1,024 characters; each component is limited to 255 UTF-16 code units. Lockfiles must be regular, nonlinked files no larger than 10 MiB. These checks reduce common cross-platform incompatibilities; they do not guarantee that every host filesystem or checkout path supports every accepted name. This is not a complete YAML parser or a complete validator for either agent's proprietary features. Review unsupported or agent-specific syntax manually; never treat validation as a security certification.

## Standard YAML profile (optional)

For ordinary YAML frontmatter with multiline descriptions and standard optional fields, install the optional parser once:

```sh
python -m pip install ".[yaml]"
python -m agentforge validate path/to/skill-name --profile standard
python -m agentforge inspect path/to/skill-name --profile standard
```

Use the same flag with `install`, `diff` and `lock`. This profile accepts the standard fields described in the [Agent Skills specification](https://agentskills.io/specification), but retains the tool's narrower ASCII naming, file-size and link restrictions. It rejects duplicate keys, anchors/aliases, non-string metadata values, unknown extensions and excessive nesting. It does not attempt to honor or grant permissions described in `allowed-tools`. File contents are never rewritten. The default portable profile still has no runtime dependencies and does not require PyYAML.

## Example skills

See the [eight original examples](registry/README.md), including release check, incident handoff, dependency review and documentation review.

## Trust and limitations

Only the explicit `registry fetch` command performs network access, to a pinned GitHub raw URL. Other commands remain offline. The CLI never executes bundled scripts. Skills can still supply risky instructions or code to an agent: inspect them before installing and only use trusted sources. Do not run on files being concurrently modified by another process. Single-skill and batch installation attempt rollback across selected targets on normal apply errors. Versioned package reconciliation additionally records a recovery plan before moving installed content; an explicit recovery command can reverse interrupted changes when the original and expected bytes are present. Power loss, concurrent writes, disk errors and interrupted single-skill or batch restores may still leave partial state. See [SECURITY.md](SECURITY.md).

### Verify executable bits (POSIX)

```sh
agentforge lock skills/release-check --permissions --output permissions.lock.json
agentforge verify-lock permissions.lock.json --project . --strict
```

This optional schema 2 checks the owner-executable bit alongside SHA-256 content.
It requires POSIX; Windows refuses the permission-aware lock rather than falsely
reporting success. The default portable schema 1 and package/registry formats
still check content only. See [security controls](SECURITY.md).

## Development

```sh
python -m pip install -e ".[dev,yaml]"
python -m unittest discover -s tests -v
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
```

To reproduce the Python 3.12 standard-library line coverage report after installing the optional YAML profile:

```sh
python -m trace --count --missing --summary --coverdir build/coverage --module unittest discover -s tests -q
```

The quality job also enforces at least 90% combined statement and branch coverage for the headless application (excluding the Tk view and module launcher); the Tk view has a separate virtual-display interaction test. Coverage is not independent security validation or real-world usage.

The CI matrix tests Python 3.10 and 3.12 on Linux, Windows and macOS. See [workflow runs](https://github.com/Bu7mmmids/AgentForge/actions) for the results for each commit.

## References

- [Codex skills paths](https://developers.openai.com/api/reference/cli)
- [Claude Code skills](https://code.claude.com/docs/en/skills)

## Status and license

See [releases](https://github.com/Bu7mmmids/AgentForge/releases) for published versions and checksums. This project is in early development; independent security review and sustained community adoption are not yet established. Licensed under the [MIT License](LICENSE). Maintainer: Bu7mmmids. See [docs/RELEASE.md](docs/RELEASE.md). No affiliation with or endorsement by Anthropic or OpenAI.
