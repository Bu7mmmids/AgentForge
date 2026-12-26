# Verify skill inventories in GitHub Actions

AgentForge provides a composite action for verifying existing project-local skills against a reviewed lockfile. It requires Python 3.10+ on the runner; it does not install or invoke skills or fetch dependencies.

## Prepare your project

Use the CLI to inspect your source skills, install the approved copies, and produce the lockfile. For example, from your project root after installing AgentForge:

```sh
agentforge inspect skills/release-check
agentforge install skills/release-check --project . --apply
agentforge lock skills/release-check > skills.lock.json
agentforge verify-lock skills.lock.json --project .
```

Commit the lockfile and installed skill trees, or, provision the approved copies with `agentforge sync-lock skills.lock.json --source skills --project . --apply` before verification. The source folders and reviewed lock must already be available in the checkout. The inventory hashes raw bytes, so ensure that line-ending conversion does not change locked files on different runners. Review changes to both the files and lockfile before merging.

## Workflow

Create `.github/workflows/skills.yml` in a consumer repository. This example pins a previously verified AgentForge action and the setup actions to full commit SHAs. Review each pinned source before use; update pins through reviewed changes.

```yaml
name: Verify agent skills
on: [push, pull_request]
permissions:
  contents: read
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5
        with:
          python-version: '3.12'
      - uses: Bu7mmmids/AgentForge@cf4bb23b4a752353e170a09ccdab9973eb596edf
        with:
          lockfile: skills.lock.json
          project: .
          target: both
          strict: "true"
```

All four inputs are optional. The default checks both Codex and Claude Code layouts at the checkout root. Set `target` to `codex` or `claude` to check only that layout. Paths must be checkout-relative, existing, and free of symbolic links and reparse points. Missing or changed locked files fail verification; malformed inputs also fail. The verification cannot establish that a skill is trustworthy, nor identify changes to both the lockfile and skills. With `strict: "true"`, every unlisted entry in the selected project skill roots fails verification without reading its contents. Leave strict disabled if the project intentionally has additional unmanaged entries. Configure code review and branch protection to control such changes.

The action itself executes the AgentForge verifier, so review its pinned source before use. It performs no network requests and never executes skill scripts. This example demonstrates integration, not evidence of adoption by another project.
