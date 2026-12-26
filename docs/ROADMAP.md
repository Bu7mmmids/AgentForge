# Roadmap

The current scope is safe, local-first skill distribution and verification.
Priorities are based on reproducible user and engineering feedback, not
artificial activity or promised dates.

## Next validation priorities

- Obtain independent security review of input handling, filesystem assumptions,
  registry provenance, transaction recovery and supply-chain controls.
- Collect genuine first-run feedback on supported platforms; reproduce reported
  failures before modifying the installation workflow.
- Extend real-display tests on Windows and macOS when supported runners are
  available, in addition to current Linux virtual-display and headless checks.
- Compare bounded performance measurements on representative hardware.
- Evaluate signed provenance for registry bundles and releases. Hashes alone
  establish content identity, not publisher identity.

See [contributing](../CONTRIBUTING.md) and the
[security disclosure policy](../SECURITY.md) to report findings.
