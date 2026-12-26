# Roadmap

The current scope is safe, local-first skill distribution and verification.
Priorities are based on reproducible user and engineering feedback, not
artificial activity or promised dates.

## Next validation priorities

- Obtain independent security review of input handling, filesystem assumptions,
  registry provenance, transaction recovery and supply-chain controls.
- Collect genuine first-run feedback on supported platforms; reproduce reported
  failures before modifying the installation workflow.
- Verify native Windows and macOS GUI smoke results for each candidate in
  addition to Linux virtual-display tests. Collect real desktop feedback.
- Compare bounded performance measurements on representative hardware.
- Validate the attested candidate workflow end to end before using it for a
  future release. Hashes alone establish content identity, not publisher identity.

See [contributing](../CONTRIBUTING.md) and the
[security disclosure policy](../SECURITY.md) to report findings.
