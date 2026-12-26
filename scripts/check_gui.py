"""Render and exercise Tk using temporary project files under a real display."""

import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from unittest.mock import patch

from agentforge.gui import Session
from agentforge.gui_view import DesktopWindow

root = tk.Tk()
try:
    view = DesktopWindow(root)
    root.update_idletasks()
    root.update()
    assert root.title() == "AgentForge — Package Manager"
    assert root.winfo_width() >= 660
    registry = Path(__file__).resolve().parents[1] / "registry"
    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory).resolve()
        lock = project / "desired.json"
        # Exercise actual field validation and the save dialog (no external writes).
        with patch.object(messagebox, "showerror") as error:
            view.guard(view.preview)
            error.assert_called_once()
        assert "Choose registry first" in view.status.get()
        assert view.apply_button.instate(["disabled"])
        view.fields["registry"].set(str(registry))
        view.fields["project"].set(str(project))
        view.fields["requests"].set("release-check@1.0.0")
        with patch("agentforge.gui_view.filedialog.asksaveasfilename", return_value=str(lock)):
            view.guard(view.create)
        assert lock.is_file()
        assert view.fields["desired"].get() == str(lock)
        assert "New lock created" in view.status.get()
        with patch("agentforge.gui_view.filedialog.askdirectory", return_value=""):
            view.pick("project", directory=True)
        assert view.fields["project"].get() == str(project)
        view.preview()
        assert not view.apply_button.instate(["disabled"])
        assert sorted(p.name for p in project.iterdir()) == ["desired.json"]
        view.target.set("codex")
        assert view.apply_button.instate(["disabled"])
        view.preview()
        # Cancelling must preserve the preview and leave the project untouched.
        with patch("agentforge.gui_view.messagebox.askyesno", return_value=False):
            view.apply()
        assert not view.apply_button.instate(["disabled"])
        assert sorted(p.name for p in project.iterdir()) == ["desired.json"]
        # A stale lock must be rejected even if a GUI preview is still visible.
        original = lock.read_bytes()
        alternate = project / "alternate.json"
        Session().create_lock(registry, "decision-record@1.0.0", alternate)
        lock.write_bytes(alternate.read_bytes())
        with (
            patch("agentforge.gui_view.messagebox.askyesno", return_value=True),
            patch.object(messagebox, "showerror") as error,
        ):
            view.guard(view.apply)
            error.assert_called_once()
        assert view.apply_button.instate(["disabled"])
        assert "Preview again" in view.status.get()
        assert not (project / ".agents").exists()
        lock.write_bytes(original)
        alternate.unlink()
        view.preview()
        with patch("agentforge.gui_view.messagebox.askyesno", return_value=True):
            view.apply()
        assert view.apply_button.instate(["disabled"])
        view.verify()
        assert '"status": "identical"' in view.report.get("1.0", "end")
        assert "IDENTICAL" in view.summary.get("1.0", "end")
    print(
        "Tk desktop rendered; validation, creation, cancellation, stale preview and verify passed"
    )
finally:
    root.destroy()
