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
