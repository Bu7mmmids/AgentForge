# Changelog

## 0.8.0

- Bound actual input reads and reject unsafe direct workspace and registry API inputs.
- Improve first-run diagnostics, error handling, GUI confirmation and stale-preview checks.
- Simplify README and add a detailed command reference and local-link regression checks.
- Pin GitHub Actions by full commit SHA, disable persisted checkout credentials and track action updates with Dependabot.
- Enforce 95% combined headless coverage with two-decimal precision; expand failure and recovery tests.
- Add a reproducible disposable performance smoke exercise and a roadmap for independent validation.

## 0.7.0

- Add a read-only doctor, disposable demo, and readable desktop summaries with exact JSON details.
- Bound strict project-root listing and roll back normal single-skill multi-target apply failures.
- Add optional POSIX owner-executable bit lock schema 2; retain default content-only schema 1.
- Persist reviewed package recovery plans and support explicit preview/recovery after interruption.
- Enable strict Mypy and enforce a 90% combined headless branch/statement coverage gate.
- Document onboarding, recovery, limitations and previous-version compatibility.

## 0.6.0

- Separate CLI parsing, filesystem checks, skill validation, lockfiles and workspace operations.
- Isolate registry resolution, transaction planning and recovery, and reporting.
- Separate the Tk view from its headless review session while preserving the CLI interface.
- Add typed records, pinned development tooling, formatting, linting and application type checks to CI.
- Preserve the dependency-free portable runtime and existing package and lock formats.

## 0.5.0

- Add explicit, SHA-256-pinned GitHub registry bundle publishing, inspection and download with no implicit installation.
- Add an interactive Tk desktop manager with reviewed preview/apply, lock creation and verification.
- Expand the example registry to eight original skills and add a reproducible demo and security model.
- Test corrupt bundles, traversal paths, dependency cycles, network restrictions and GUI plan changes.

## 0.4.0

- Add a versioned offline registry, exact dependency resolution, explicit lock-to-lock upgrades and removals with retained backups, verification, and a read-only HTML dashboard.
- Discover validated skills in a local catalog with search; list installed project-local skill entries without reading their contents.
- Write a deterministic UTF-8 lockfile directly with `lock --output PATH`, avoiding shell-dependent encoding and rejecting existing files.

## 0.3.0

- Restore all approved skills from a reviewed lockfile and local source root with one explicit, preflighted batch command.

## 0.2.0

- Optional strict lock verification rejects unlisted entries in selected project skill roots.
- Common cross-platform naming hazards, file/parent conflicts, path depth and case/normalization collisions are rejected.
- Reject symbolic links and Windows reparse points before directory descent.
- Bound lockfile generation size and reject linked or nonregular lock inputs.
- End-to-end CLI tests and standard-library line coverage reporting.

- Deterministic SHA-256 lockfiles and drift verification across Codex and Claude Code project layouts.
- Optional standard YAML validation profile for common Agent Skills frontmatter.
- Read-only GitHub composite action with a consumer integration guide.
- CLI version command and explicit MIT package metadata.

The portable profile remains dependency-free. Lockfiles cover explicitly listed skills by default; strict verification additionally detects unlisted project skill entries. Neither mode proves safety. Standard YAML validation intentionally rejects aliases, duplicate keys, unknown extensions and non-string metadata.

## 0.1.0

- Initial preview with portable manifest validation, file inspection, explicit non-overwriting installation and drift comparison.
