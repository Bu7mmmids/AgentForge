# Changelog

## 0.2.0

- Deterministic SHA-256 lockfiles and drift verification across Codex and Claude Code project layouts.
- Optional standard YAML validation profile for common Agent Skills frontmatter.
- Read-only GitHub composite action with a consumer integration guide.
- CLI version command and explicit MIT package metadata.

The portable profile remains dependency-free. Lockfiles cover explicitly listed skills; they do not prove safety or detect unrelated skills. Standard YAML validation intentionally rejects aliases, duplicate keys, unknown extensions and non-string metadata.

## 0.1.0

- Initial preview with portable manifest validation, file inspection, explicit non-overwriting installation and drift comparison.
