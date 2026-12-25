# Security
Treat skills as untrusted text and code. Inspect every file and its provenance before use. File hashes identify content and do not prove safety. AgentForge does not sandbox skills, audit prompt injection, or guarantee safe execution by an agent.
Report vulnerabilities privately to the maintainer using [GitHub private vulnerability reporting](https://github.com/Bu7mmmids/AgentForge/security/advisories/new). Do not include credentials or private project data in public issues.

Path checks reject links and Windows reparse points in inspected skill trees, known nonportable names and case/Unicode-normalization collisions. Inspection is bounded by per-skill byte and entry limits; it is not a sandbox or a defense against concurrent changes to files.
