# Desktop package manager

Run `agentforge gui` with Python 3.10+ that includes tkinter and a graphical desktop. Check Tk availability with `python -m tkinter`. Headless systems can use the CLI without Tk. Some Linux distributions require the separately packaged Tk system component.

1. Choose a local registry and disposable project.
2. Enter exact requests such as `release-check@1.0.0 decision-record@1.0.0` and click **Create new lock**. Select a new JSON filename. Or browse to an existing reviewed desired lock.
3. For updates/removals, select the actual previously applied lock. To remove the managed set, create an empty desired lock by entering `--empty`.
4. Select Codex, Claude or both and click **Preview changes**. Review source content and paths.
5. Click **Apply reviewed plan** and confirm. The application revalidates the lock and compares the latest plan with the preview. Changing inputs disables Apply. Managed modified files are not overwritten; old copies are retained in recovery backups.
6. Click **Verify installed**. Keep the desired lock as the actual last-applied lock only after successful verification.

The desktop shares the CLI reconciliation engine. It does not fetch remotely or execute skills. The Summary tab shows actions, package names, targets, paths and drift; JSON details preserves the exact report. Changing inputs disables Apply and marks the preview as stale. It is not a general-purpose IDE, filesystem sandbox or signature verifier. Review dependencies and lock hashes manually. No concurrent filesystem writers are supported.

The hosted Python 3.12 matrix runs the actual Tk widget smoke exercise on Linux
(with Xvfb), Windows and macOS. A runner without working Tk/display support
fails that step rather than silently skipping it. These checks exercise controls
and disposable filesystem operations; they do not replace tests on real users’
desktops, accessibility testing or visual review. Check CI results for the exact
commit before making platform-support claims.
