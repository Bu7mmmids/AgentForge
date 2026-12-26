# Local package manager (v0.4.0 candidate)

Use the checked-out source or the matching published package once released. All operations are offline; AgentForge does not fetch code, execute skills, or contact external registries. The repository includes a small demonstration registry. Teams may maintain their own local Git-backed registry and distribute reviewed commits through their existing Git workflow.

## Registry layout

Each package has an exact numeric version and a matching skill folder:

```text
registry/
  release-check/
    1.0.0/
      package.json
      release-check/
        SKILL.md
```

```json
{"name":"release-check","version":"1.0.0","requires":{},"profile":"portable"}
```

Dependencies map names to exact versions (for example `{"decision-record":"1.0.0"}`). Only one version per skill can be installed into a project target; conflicting requirements, cycles and unavailable versions fail resolution. Package metadata is separate from the installed skill; only skill files are copied. Profiles are `portable` or `standard` (optional YAML parser required for standard). Version ranges, prereleases, automatic latest selection and remote downloading are not supported. The resolver caps the lock at 100 packages.

## Install a reviewed set

From a checkout, with an existing **disposable** project directory:

```sh
python -m agentforge package versions release-check --registry registry
python -m agentforge package resolve release-check@1.0.0 --registry registry --output approved.json
python -m agentforge package apply approved.json --registry registry --project /path/to/disposable-project
# Review source, lockfile and preview before applying:
python -m agentforge package apply approved.json --registry registry --project /path/to/disposable-project --apply
python -m agentforge package verify approved.json --project /path/to/disposable-project
python -m agentforge package dashboard approved.json --project /path/to/disposable-project --output status.html
```

Use the correct local project path on your OS. Installed CLI users can replace `python -m agentforge` with `agentforge`. The HTML dashboard is an offline read-only snapshot; open it in a browser. No skills or scripts run and no credential is needed. Status checks cover only locked packages; unrelated project entries are not inspected.

## Update or remove

Resolve a new desired set to a **new** JSON file. Provide the actual previously applied reviewed lock alongside the desired lock. Use the same project and target selection as the earlier installation. Never supply a fabricated previous lock or use this operation to adopt an unmanaged directory. The tool refuses existing unmanaged skills and skills with changed bytes. Missing managed copies may be reinstalled. Version changes with identical file contents require no copy.

```sh
python -m agentforge package resolve release-check@1.0.0 issue-triage@1.0.0 --registry registry --output next.json
python -m agentforge package apply next.json --previous approved.json --registry registry --project /path/to/disposable-project
# Review, then run the same command with --apply.
```

To remove a package, resolve remaining requested packages (dependencies are automatically included), then apply the desired lock with the previous lock. To remove all managed skills:

```sh
python -m agentforge package resolve --empty --registry registry --output empty.json
python -m agentforge package apply empty.json --previous next.json --registry registry --project /path/to/disposable-project
# Review, then run with --apply.
```

Keep the new lock as the actual last-applied lock only after successful application and verification. The tool does not maintain implicit installed-version state. For an update or removal, the displaced skill directories are retained under the reported `.agentforge-transaction-*/backup/` directory. Keep these backups private and excluded from version control; review them before any manual cleanup. The staging and backup location must be on a compatible local filesystem. On an ordinary failure, AgentForge attempts to restore earlier changes; interruptions, rollback errors and concurrent filesystem mutations may leave partial state and a recovery directory. Do not run concurrent writes, or use the tool against a hostile filesystem.

Hashes establish content identity, not safety or authenticity. Review registry commits, package metadata, skill contents and locks; no cryptographic signatures or remote registry service are provided. Package metadata and the local registry layout are AgentForge conventions, not official Claude Code or Codex formats. The dashboard checks integrity, not successful use within an AI agent.
