# AgentForge

A local-first package manager for inspecting, sharing and reconciling portable
agent skills across Codex and Claude Code. Review files, preview changes, install
approved skills and detect drift without executing skill scripts.

## Install and try

Python 3.10+; the portable profile needs no runtime dependencies or API keys.
Download the wheel and SHA256SUMS.txt from the [latest release](https://github.com/Bu7mmmids/AgentForge/releases/latest).
Use the [trial guide](docs/TRIAL.md) to verify the checksum and create an isolated
environment. Then run:

```sh
agentforge --version
agentforge doctor
agentforge demo
```

The demo uses a temporary directory: preview, install, verify, detect deliberate
drift and clean up. It does not touch your existing projects or contact the network.

From a matching source checkout, install with `python -m pip install -e .`.
The same CLI is available as `python -m agentforge`.

## First real project

From a source checkout, use the bundled example for a reviewed trial:

```sh
python -m agentforge inspect skills/release-check
python -m agentforge install skills/release-check --project .
# Review the preview before writing:
python -m agentforge install skills/release-check --project . --apply
python -m agentforge lock skills/release-check --output skills.lock.json
python -m agentforge verify-lock skills.lock.json --project . --strict
```

Use `--target codex` or `--target claude` consistently if you need only one layout.

| Target | Project-local skill directory |
| --- | --- |
| Codex | `.agents/skills/<name>/` |
| Claude Code | `.claude/skills/<name>/` |

Restart or open a new agent session after installation. A lockfile describes
reviewed bytes; it does not grant permission or prove that a skill is safe.

## Workflows and documentation

| Goal | Guide |
| --- | --- |
| Install, troubleshoot and choose a target | [Quick start](docs/QUICKSTART.md) |
| Validate, inspect, compare, lock and restore skills | [Command reference](docs/COMMANDS.md) |
| Resolve exact versions, update and recover packages | [Package manager](docs/PACKAGES.md) |
| Explore eight original skills | [Registry catalog](registry/README.md) |
| Retrieve a pinned, checksummed registry bundle | [Registry guide](docs/REGISTRY.md) |
| Use the optional desktop interface | [Desktop guide](docs/DESKTOP.md) |
| Verify approved skills in GitHub Actions | [CI guide](docs/CI.md) |
| See sample results and a workflow diagram | [Demo](docs/DEMO.md) |
| Review security controls and their limits | [Security](SECURITY.md) · [Threat model](docs/THREAT_MODEL.md) |
| Reproduce bounded performance checks | [Performance](docs/PERFORMANCE.md) |
| Review outstanding validation work | [Roadmap](docs/ROADMAP.md) |

## Trust and safety

AgentForge previews writes by default and refuses conflicting installations.
It never executes skills. Only the explicit registry fetch command contacts
the network, using a pinned GitHub raw URL and an expected SHA-256 digest.
Review provenance, instructions and code before allowing any agent to use a skill.
Do not run on a concurrently modified filesystem. Interrupted versioned package
transactions may be recoverable; consult the package guide. Hashes are not
signatures or guarantees of safe execution.

## Development

```sh
python -m pip install -e ".[dev,yaml]"
python -m ruff check agentforge action scripts tests
python -m ruff format --check agentforge action scripts tests
python -m mypy agentforge
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
```

CI tests Linux, Windows and macOS on Python 3.10 and 3.12 and verifies a clean
wheel installation. The headless application has a combined branch/statement
coverage gate; the Tk view is separately exercised under a virtual display.
See [architecture](docs/ARCHITECTURE.md), [contributing](CONTRIBUTING.md) and
[actual workflow results](https://github.com/Bu7mmmids/AgentForge/actions).

## Status and license

Early development; independent security review and sustained community adoption
are not established. [Releases and checksums](https://github.com/Bu7mmmids/AgentForge/releases)
are version-specific. [MIT License](LICENSE). Maintainer: Bu7mmmids.
No affiliation with or endorsement by Anthropic or OpenAI.

References: [Codex CLI](https://developers.openai.com/api/reference/cli) ·
[Claude Code skills](https://code.claude.com/docs/en/skills).
