# Try AgentForge in a disposable project

This exercise uses the v0.8.0 release wheel and an example skill. If that release has not been published yet, use a matching source checkout and run the development checks instead. It tests the CLI behavior without invoking an AI agent or changing an existing project.

1. Download or clone this repository. Open its root in a terminal.
2. Download the v0.8.0 wheel and checksum from the [release](https://github.com/Bu7mmmids/AgentForge/releases/tag/v0.8.0). Verify the expected SHA-256 from that release with `python -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('agentforge_local-0.8.0-py3-none-any.whl').read_bytes()).hexdigest())"`.
   Create a Python 3.10+ virtual environment in the checkout and use its Python without requiring shell activation.

   Linux/macOS:

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install --no-deps ./agentforge_local-0.8.0-py3-none-any.whl
   .venv/bin/python scripts/try_agentforge.py
   ```

   Windows PowerShell:

   ```powershell
   py -3 -m venv .venv
   .venv\Scripts\python.exe -m pip install --no-deps ./agentforge_local-0.8.0-py3-none-any.whl
   .venv\Scripts\python.exe scripts/try_agentforge.py
   ```

3. Expect preview without writes, restoration into both agent layouts, successful strict verification and deliberate drift detection. The final attempted restore must reject the altered installed skill. The script removes its temporary workspace on exit.
4. If this matches your needs, try the same workflow with your own reviewed source skills in a disposable copy of your repository. See [CI integration](CI.md). Never include private or unapproved source materials in feedback.

The trial captures raw lockfile bytes directly from the CLI instead of using shell redirection, which can change encodings in older Windows PowerShell versions. It does not test the agent's interpretation of a skill or prove that skill contents are safe. An automated trial is not independent user feedback.

## Tell us what happened

If you actually try AgentForge, report the outcome via the [integration feedback issue template](https://github.com/Bu7mmmids/AgentForge/issues/new/choose). Include your OS, Python and AgentForge versions, whether the steps worked, and what would make the tool more useful. Feedback is welcome even if you encountered problems. Do not share secrets or private project files.

