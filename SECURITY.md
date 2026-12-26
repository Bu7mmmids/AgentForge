# Security
Treat skills as untrusted text and code. Inspect every file and its provenance before use. File hashes identify content and do not prove safety. AgentForge does not sandbox skills, audit prompt injection, or guarantee safe execution by an agent.
Report vulnerabilities privately to the maintainer using [GitHub private vulnerability reporting](https://github.com/Bu7mmmids/AgentForge/security/advisories/new). Do not include credentials or private project data in public issues.

Path checks reject links and Windows reparse points in inspected skill trees, known nonportable names and case/Unicode-normalization collisions. Inspection is bounded by per-skill byte and entry limits; it is not a sandbox or a defense against concurrent changes to files.

## Explicit remote registry and desktop
Only `registry fetch` contacts the network; fixed HTTPS raw.githubusercontent.com path, full commit and expected SHA-256 required, redirects denied, bounded response, no credentials or implicit installation. A trusted checksum establishes identity, not authorship, safety or absence of malicious instructions. The caller must independently review origin, content and expected digest. GitHub is a distribution host, not a signer or security certifier.

The desktop is a local Tk window with no web listener. It uses the same reconciliation engine and requires an unchanged preview before confirmed apply. Package updates/removals retain displaced files; rollback is best effort, not crash-safe. Do not run on a hostile or concurrently modified filesystem. No independent penetration test or security certification has been completed. See [the threat model](docs/THREAT_MODEL.md).
