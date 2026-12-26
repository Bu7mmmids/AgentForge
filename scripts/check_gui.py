"""Render and exercise Tk using temporary project files under a real display."""

import tempfile
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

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
        view.session.create_lock(registry, "release-check@1.0.0", lock)
        view.fields["registry"].set(str(registry))
        view.fields["project"].set(str(project))
        view.fields["desired"].set(str(lock))
        view.preview()
        assert not view.apply_button.instate(["disabled"])
        assert sorted(p.name for p in project.iterdir()) == ["desired.json"]
        view.target.set("codex")
        assert view.apply_button.instate(["disabled"])
        view.preview()
        with patch("agentforge.gui_view.messagebox.askyesno", return_value=True):
            view.apply()
        assert view.apply_button.instate(["disabled"])
        view.verify()
        assert '"status": "identical"' in view.report.get("1.0", "end")
        assert "IDENTICAL" in view.summary.get("1.0", "end")
    print("Tk desktop rendered; preview, invalidation, apply and verify succeeded")
finally:
    root.destroy()
