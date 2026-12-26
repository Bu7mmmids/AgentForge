# Start using AgentForge

## 1. Install and try it safely

Python 3.10 or newer is required. Download the wheel and SHA256SUMS.txt from the
[release page](https://github.com/Bu7mmmids/AgentForge/releases/latest), and
follow the [checksum and virtual-environment steps](TRIAL.md). Then:

```sh
agentforge --version
agentforge doctor
agentforge demo
```

The demo operates only in a disposable temporary directory. No credentials,
cloud subscription or AI agent are needed. It tests the preview, installation
into both layouts, integrity verification, and deliberate drift detection.

The main command help lists the available workflows and their purpose.
For detailed options use `agentforge install --help` or
`agentforge package --help`. If you prefer the graphical interface, run
`agentforge gui` (requires Tk and a display).

## 2. First real project

Use a reviewed local skill directory named to match the name in its SKILL.md
frontmatter. From your existing project root:

```sh
agentforge inspect /path/to/reviewed-skill
agentforge install /path/to/reviewed-skill --project .
# Read the destination and confirm it is the project you intend to change.
agentforge install /path/to/reviewed-skill --project . --apply
agentforge lock /path/to/reviewed-skill --output skills.lock.json
agentforge verify-lock skills.lock.json --project . --strict
```

Replace the example path with your actual skill directory. On Windows use a
quoted Windows path if it contains spaces. Choose one layout with
`--target codex` or `--target claude` consistently for install and verify.
Commit a reviewed lock alongside the source (not inside the skill). Never
commit proprietary skills or private recovery directories without permission.

If you only need to inspect your setup, run `agentforge doctor --project .`.
It lists both destination paths and optional components without writing files.
Use `agentforge doctor --json` for scripts; its output format is unchanged.
If a command reports a path conflict, stop and inspect that exact directory
before attempting an install or recovery.

## 3. Choose your next workflow

- [Desktop manager](DESKTOP.md): preview and apply locally through a graphical UI.
- [Package manager](PACKAGES.md): exact dependency versions, upgrades and recovery.
- [CI verification](CI.md): verify approved skill bytes in GitHub Actions.
- [Security](../SECURITY.md): what is and is not verified.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| `agentforge` not found | Activate the environment or use its Python with `-m agentforge`. |
| Optional YAML is missing | Install the matching wheel with the optional `[yaml]` extra or use the portable profile. |
| Tk is missing or the display fails | Use the CLI; on Linux install your distribution's Tk system component if desired. |
| Existing skill differs | Review the diff; never overwrite unrelated local edits. |
| Lockfile already exists | Keep the original for review and choose a new output filename. |
| Strict verification flags unlisted entries | Review each extra skill; do not delete them blindly. |
| Executable bit changed | On POSIX, inspect and restore the intended mode from a trusted source; schema 2 verifies owner-executable bits only. |
| Package apply interrupted | Stop writers; see the [recovery procedure](PACKAGES.md#recover-an-interrupted-package-transaction-v07). |

Exit code 0 means success, 1 means detected drift or invalid catalog entries,
and 2 means a command/input error. Preview never means approval to execute a
skill. A hash identifies reviewed bytes and does not prove trust.
