# GitHub-hosted registry bundles

A bundle contains package metadata and file bytes with SHA-256 hashes. GitHub stores the catalog under `registry/`; it is not a hosted API or an independently curated marketplace. Only the explicit fetch command connects to the network.

## Discover and obtain a bundle

Browse the [catalog](../registry/README.md). From a trusted, reviewed repository commit, record the full 40-character commit SHA and the separately verified full SHA-256 of its bundle. Replace the uppercase placeholders below. Never trust a checksum merely because it was delivered by the same unreviewed source.

```sh
agentforge registry fetch --repo Bu7mmmids/AgentForge --commit COMMIT_SHA --sha256 BUNDLE_SHA256 --output bundle.json
agentforge registry inspect bundle.json
agentforge registry unpack bundle.json --output local-registry
# After reviewing the listing:
agentforge registry unpack bundle.json --output local-registry --apply
```

Fetch downloads only `registry/bundle.json` from raw.githubusercontent.com over HTTPS, disallows redirects, checks the supplied digest before writing, and rejects existing output files. Unpack previews by default, checks all file hashes and dependency consistency, writes only to a new directory and validates skill manifests. Review extracted skill contents and provenance before resolving and applying any packages. Use a trusted, serially accessed local filesystem; output parents must not contain links. A malformed or interrupted write may leave an incomplete output; inspect before using.

## Publish a registry

Maintain the structure in [the package guide](PACKAGES.md). Generate a deterministic bundle to a new filename:

```sh
agentforge registry pack --registry registry --output bundle.next.json
```

Review the complete file changes and checksum, replace the old version deliberately in Git, and commit the reviewed bundle as `registry/bundle.json`. Publish the immutable commit and SHA-256 out of band. CI checks that the bundled registry matches the source. Bundles are limited to 100 package versions and 10 MiB of encoded JSON. Use Git branches/tags for discovery, but fetch requires an exact commit SHA. No auto-updates, authentication, arbitrary URL, package signatures or semantic version ranges.
