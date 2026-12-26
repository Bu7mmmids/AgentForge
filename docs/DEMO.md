# AgentForge workflow demo

```mermaid
flowchart LR
  R[Reviewed Git registry] --> B[Pinned bundle]
  B --> L[Local registry]
  L --> K[Exact lock]
  K --> P[Preview changes]
  P --> A[Explicit apply]
  A --> C[Codex project skills]
  A --> D[Claude project skills]
  C --> V[Verify hashes]
  D --> V
  V --> H[Offline HTML status report]
```

Run commands from a checkout with a new disposable project directory, not an existing work project:

```sh
python -c "from pathlib import Path; Path('disposable-project').mkdir()"
python -m agentforge package resolve release-check@1.0.0 test-plan@1.0.0 --registry registry --output demo-lock.json
python -m agentforge package apply demo-lock.json --registry registry --project disposable-project
python -m agentforge package apply demo-lock.json --registry registry --project disposable-project --apply
python -m agentforge package verify demo-lock.json --project disposable-project
python -m agentforge package dashboard demo-lock.json --project disposable-project --output demo-status.html
```

The included [example HTML snapshot](demo-dashboard.html) is generated from the actual example workflow in a disposable temporary project. Four entries means two skills installed in two target layouts; it is an internal demonstration, not external adoption evidence. The [desktop interface](DESKTOP.md) enables the same review and apply process without command-line arguments.
