---
name: release-check
description: Review a software release candidate for tests, version consistency, migration risks, documentation, and known blockers before publishing.
---
# Release readiness check
1. Identify release scope and baseline from the repository and the requested change.
2. Inspect version declarations, changelog, dependency changes, migrations and configuration.
3. Run the project's documented tests and checks where available. Do not fabricate a passing result.
4. Separate blocking findings from optional improvements. Include file references and observed command results.
5. Report a go/no-go recommendation and unverified items. Do not tag, publish, deploy, or change production without explicit authorization.
