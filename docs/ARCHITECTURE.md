# Architecture and development checks

AgentForge uses a dependency-free portable runtime with an optional YAML profile.
The CLI and Tk desktop delegate to the same local operations.

| Module | Responsibility |
| --- | --- |
| `cli`, `packages` | Argument parsing, command dispatch and compatibility exports |
| `filesystem` | Path validation, bounded traversal and file inventories |
| `skills`, `locks` | Skill metadata validation and reviewed lockfiles |
| `workspace` | Project-local installation, comparison and sync |
| `package_index` | Exact version resolution and package-lock validation |
| `transactions` | Read-only preflight, verified staging, journaled apply and recovery |
| `reporting` | Package verification and offline HTML output |
| `recovery` | Bounded persistent package recovery plan and explicit reversal |
| `onboarding`, `presentation` | Read-only diagnostics, disposable demo and readable reports |
| `registry` | Explicit bundle publication and retrieval |
| `gui`, `gui_view` | Headless review session and optional Tk presentation |
| `types`, `errors` | Shared record contracts and domain errors |

The transaction layer verifies sources and destinations before writing, stages
the reviewed bytes and records moves so a failed operation can be reversed.
Existing changed or unmanaged skills are refused. The system does not run skill
contents. A hash attests to integrity, not trust; concurrent writers are not
supported. See [SECURITY.md](../SECURITY.md).

Existing commands and default lock formats remain compatible with version 0.6.0. Optional POSIX schema 2 skill locks are new.
Existing public imports from `agentforge.cli` and `agentforge.packages` remain
available; new internal code should use the owning module directly.

## Reproduce development checks

In a clean virtual environment from the repository root:

```sh
python -m pip install -e ".[dev,yaml]"
python -m ruff check agentforge action scripts tests
python -m ruff format --check agentforge action scripts tests
python -m mypy agentforge
python -m unittest discover -s tests -v
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
```

The application requires explicit function annotations. Dynamic JSON and YAML
are still validated at runtime. Mypy is scoped to the application; it runs in strict mode with two targeted exceptions for untyped PyYAML stub calls. These checks supplement, rather than replace,
behavioral tests and security review. CI also tests the portable and YAML
profiles on Linux, Windows and macOS, builds and installs a wheel, and renders
the Tk interface on Linux under a virtual display. Headless application coverage
combines statements and branches; CI enforces 95%. The widget view and module
launcher are excluded from this metric; the GUI has a separate interaction check covering field validation, lock creation,
dialog cancellation, stale preview rejection, apply and verification.

The workflow pins external actions to reviewed full commit SHAs and disables
checkout credential persistence. Dependabot proposes weekly GitHub Actions
updates; review each proposed change and its checks before merging. These
controls reduce mutable-tag and token exposure risks; they do not constitute
a dependency audit or independent certification.

For an advisory scan of the optional runtime profile, create a disposable virtual
environment, install the matching package with its YAML extra and pip-audit,
then run `python -m pip_audit --local`. The scan covers installed packages
and known advisories from its service at the time of the scan; it is not a
source audit, verification of every permitted version, or a security guarantee.
