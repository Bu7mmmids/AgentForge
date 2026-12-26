# Security review scope

| Risk | Implemented control | Residual risk |
| --- | --- | --- |
| Remote bundle tampering | Exact commit and externally reviewed SHA-256, bounded HTTPS, no redirects | Compromised publisher or trusted pin |
| Bundle traversal and file collisions | Relative path, normalization, manifest and file hash checks | Concurrent or hostile local filesystem |
| Oversized local input | Limit actual reads of skill files, lockfiles, package metadata and registry bundles; reject files beyond configured limits | Not protection against hostile concurrent path replacement or all resource exhaustion |
| Unsafe direct Python calls | Skill destinations validate target and name; registry unpack revalidates paths, hashes, dependencies and record keys before writes | No protection against hostile concurrent filesystem modification |
| Prompt injection in skills | Never execute skill content; explicit inspection and review | Skills may still instruct agents unsafely |
| Destructive update | Preview, actual prior lock, refuse unmanaged/modified content, retained backups | Interruption, rollback failure, user-supplied incorrect previous lock |
| Unreviewed GUI changes | Compare current inputs and plan with last preview; explicit confirmation | Local user must review content and provenance |
| Supply-chain compromise | Dependency-free portable profile, optional YAML bounded parser, pinned bundle | No independent signature infrastructure, external audit or guarantees |

Report bugs and vulnerabilities via SECURITY.md. CI tests are maintainer tests; no external audit is claimed.
