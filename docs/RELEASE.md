# Release process

1. Review merged changes and scope the version. Keep the package metadata and `agentforge.__version__` synchronized; record user-facing changes in CHANGELOG.md.
2. Run the unit tests with and without the optional YAML dependency. Check the hosted test matrix on Linux, Windows and macOS for the exact release commit.
3. Build a wheel from a clean checkout of the reviewed commit. With supported build tools installed, run:
   ```sh
   python -m pip wheel --no-deps --no-build-isolation . -w dist
   ```
4. Install the resulting wheel in a fresh virtual environment. Verify the version, command entry point and a real install/lock/verify roundtrip from outside the source tree. Confirm that the wheel includes the MIT license and correct source links. Run `python scripts/check_wheel.py dist/agentforge_local-*.whl` to reproduce the automated offline installation check (supply the exact wheel path on shells that do not expand wildcards).
5. Generate SHA-256 checksums of the exact distributable files. Publish a versioned GitHub release with the source commit, release notes, wheel and checksum file. Do not reuse a version for distinct code.
6. Check the public release page, assets and hashes. Record any unresolved limitations in the release notes.

Do not treat self-tests, internal examples or maintainer pull requests as independent adoption evidence. Feedback and integration reports must reflect actual usage.

## Attested release candidates (future releases)

After the candidate source is merged and its full CI run passes, manually run
**Build attested candidate** from the `main` branch. The workflow builds and
smoke-tests a wheel, compares a freshly packed registry against the tracked
bundle, generates SHA-256 sums, and attests all three files using GitHub Actions.
The workflow has no release or tag write access. It does not publish anything.
Download the candidate artifact from its successful run, and independently verify
each file before considering publication. For each file, substitute the exact
file path and trusted source commit SHA:

```sh
gh attestation verify FILE --repo Bu7mmmids/AgentForge --signer-workflow Bu7mmmids/AgentForge/.github/workflows/attested-candidate.yml --source-ref refs/heads/main --source-digest COMMIT_SHA --deny-self-hosted-runners
```

Compare the wheel version and checksums to the intended release, confirm
reproducibility in isolated builds, and check that the source tag will refer to
that same reviewed commit. Publish only the attested bytes, never an unrelated
local rebuild. An attestation proves build provenance, not absence of
vulnerabilities or independent review. The earlier v0.8.0 release was built
locally and has checksums, not a CI build attestation.
