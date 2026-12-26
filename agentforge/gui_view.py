"""Tk widgets and event handlers, separate from the headless review session."""

import json
import tkinter as tk
from collections.abc import Callable
from functools import partial
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .errors import SkillError
from .gui import Selection, Session
from .presentation import summarize


class DesktopWindow:
    """Local package manager view; all writes go through Session."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.session = Session()
        root.title("AgentForge — Package Manager")
        root.geometry("960x700")
        root.minsize(660, 540)
        self.content = ttk.Frame(root, padding=20)
        self.content.pack(fill="both", expand=True)
        self.content.columnconfigure(1, weight=1)
        self.content.rowconfigure(9, weight=1)
        self.fields = {
            name: tk.StringVar()
            for name in ("registry", "project", "desired", "previous", "requests")
        }
        self.target = tk.StringVar(value="both")
        self.status = tk.StringVar(value="Choose paths, then preview the proposed changes.")
        self.build_fields()
        self.build_report()
        self.build_actions()
        for variable in (*self.fields.values(), self.target):
            variable.trace_add("write", self.reset)

    def build_fields(self) -> None:
        ttk.Label(self.content, text="AgentForge", font=("TkDefaultFont", 21, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w"
        )
        ttk.Label(
            self.content,
            text="Review a local registry and lock before writing to a project. No skills run.",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 12))
        paths = (
            ("registry", "Local registry", True),
            ("project", "Project directory", True),
            ("desired", "Desired lock", False),
            ("previous", "Previous lock (optional)", False),
        )
        for row, (key, label, directory) in enumerate(paths, 2):
            ttk.Label(self.content, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Entry(self.content, textvariable=self.fields[key]).grid(
                row=row, column=1, sticky="ew", padx=10
            )
            ttk.Button(
                self.content, text="Browse…", command=partial(self.pick, key, directory)
            ).grid(row=row, column=2)
        ttk.Label(self.content, text="New lock requests").grid(row=6, column=0, sticky="w")
        ttk.Entry(self.content, textvariable=self.fields["requests"]).grid(
            row=6, column=1, sticky="ew", padx=10
        )
        ttk.Label(self.content, text="Target").grid(row=7, column=0, sticky="w", pady=4)
        ttk.Combobox(
            self.content,
            textvariable=self.target,
            values=("both", "codex", "claude"),
            state="readonly",
        ).grid(row=7, column=1, sticky="w", padx=10)

    def build_report(self) -> None:
        ttk.Label(self.content, textvariable=self.status, wraplength=680).grid(
            row=10, column=0, columnspan=3, sticky="ew", pady=(10, 0)
        )
        tabs = ttk.Notebook(self.content)
        tabs.grid(row=9, column=0, columnspan=3, sticky="nsew")
        summary_frame = ttk.Frame(tabs)
        frame = ttk.Frame(tabs)
        tabs.add(summary_frame, text="Summary")
        tabs.add(frame, text="JSON details")
        self.summary = tk.Text(summary_frame, wrap="word", height=15, state="disabled")
        scrollbar = ttk.Scrollbar(summary_frame, orient="vertical", command=self.summary.yview)
        self.summary.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.summary.pack(side="left", fill="both", expand=True)
        self.report = tk.Text(frame, wrap="none", height=15, state="disabled", font="TkFixedFont")
        scroll_y = ttk.Scrollbar(frame, orient="vertical", command=self.report.yview)
        scroll_x = ttk.Scrollbar(frame, orient="horizontal", command=self.report.xview)
        self.report.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.report.pack(fill="both", expand=True)

    def build_actions(self) -> None:
        buttons = ttk.Frame(self.content)
        buttons.grid(row=8, column=0, columnspan=3, sticky="ew", pady=12)
        ttk.Button(
            self.content, text="Create new lock…", command=partial(self.guard, self.create)
        ).grid(row=6, column=2)
        ttk.Button(buttons, text="Preview changes", command=partial(self.guard, self.preview)).pack(
            side="left", padx=(0, 8)
        )
        self.apply_button = ttk.Button(
            buttons,
            text="Apply reviewed plan",
            state="disabled",
            command=partial(self.guard, self.apply),
        )
        self.apply_button.pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Verify installed", command=partial(self.guard, self.verify)).pack(
            side="left"
        )

    def pick(self, key: str, directory: bool = False) -> None:
        value = (
            filedialog.askdirectory(parent=self.root)
            if directory
            else filedialog.askopenfilename(
                parent=self.root, filetypes=[("JSON locks", "*.json"), ("All files", "*")]
            )
        )
        if value:
            self.fields[key].set(value)

    def show(self, data: object, message: str) -> None:
        self.summary.configure(state="normal")
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", summarize(data))
        self.summary.configure(state="disabled")
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.insert("1.0", json.dumps(data, indent=2, ensure_ascii=True))
        self.report.configure(state="disabled")
        self.status.set(message)

    def required(self, key: str) -> Path:
        value = self.fields[key].get().strip()
        if not value:
            raise SkillError("Choose " + key + " first.")
        return Path(value).expanduser().absolute()

    def selection(self) -> Selection:
        return Selection(
            self.required("registry"),
            self.required("project"),
            self.required("desired"),
            self.required("previous") if self.fields["previous"].get().strip() else None,
            self.target.get(),
        )

    def reset(self, *_: object) -> None:
        self.session.approved = None
        self.apply_button.configure(state="disabled")
        self.status.set("Inputs changed. Preview again before applying.")

    def guard(self, action: Callable[[], None]) -> None:
        try:
            action()
        except (SkillError, OSError, ValueError) as exc:
            self.reset()
            self.status.set("Error: " + str(exc))
            messagebox.showerror("AgentForge", str(exc), parent=self.root)

    def create(self) -> None:
        registry = self.required("registry")
        output = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".json", filetypes=[("JSON locks", "*.json")]
        )
        if output:
            data = self.session.create_lock(registry, self.fields["requests"].get(), Path(output))
            self.fields["desired"].set(output)
            self.show(data, "New lock created. Review its contents and source before previewing.")

    def preview(self) -> None:
        data = self.session.preview(self.selection())
        self.show(data, "Preview only. Review the paths and changes; applying may retain backups.")
        self.apply_button.configure(state="normal")

    def apply(self) -> None:
        chosen = self.selection()
        if not messagebox.askyesno(
            "Apply reviewed plan?",
            "Write the reviewed changes to this project? Existing modified or unmanaged skills "
            "are refused. Backups may be retained.",
            parent=self.root,
        ):
            return
        result = self.session.apply(chosen)
        self.apply_button.configure(state="disabled")
        self.show(
            result, "Applied. Verify the result before recording the new lock as last applied."
        )

    def verify(self) -> None:
        self.show(
            self.session.verify(self.selection()),
            "Integrity snapshot: hashes do not prove that a skill is safe.",
        )
