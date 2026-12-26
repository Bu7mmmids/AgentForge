"""Tk desktop package manager; explicit reviewed local changes only."""
from dataclasses import dataclass
from pathlib import Path
import json

from .cli import SkillError, TARGETS, write_json
from .packages import load_package_lock, reconcile, resolve, verify_packages


@dataclass(frozen=True)
class Selection:
    registry: Path
    project: Path
    desired: Path
    previous: Path | None
    target: str = "both"

    def inputs(self):
        if self.target not in (*TARGETS, "both"):
            raise SkillError("Invalid target")
        desired = load_package_lock(self.desired)
        previous = load_package_lock(self.previous) if self.previous else {}
        if not desired and not previous:
            raise SkillError("Empty desired lock requires a previous lock")
        targets = list(TARGETS) if self.target == "both" else [self.target]
        return desired, previous, targets


class Session:
    """An apply requires inputs and a plan identical to the last successful preview."""
    def __init__(self):
        self.approved = None

    def preview(self, selection):
        self.approved = None
        desired, previous, targets = selection.inputs()
        report = reconcile(selection.registry, desired, previous, selection.project, targets)
        self.approved = (selection, desired, previous, report)
        return report

    def apply(self, selection):
        approved, self.approved = self.approved, None
        desired, previous, targets = selection.inputs()
        report = reconcile(selection.registry, desired, previous, selection.project, targets)
        if approved != (selection, desired, previous, report):
            raise SkillError("Inputs or plan changed. Preview again before applying.")
        return reconcile(selection.registry, desired, previous, selection.project, targets, apply=True)

    def create_lock(self, registry, requests, output):
        self.approved = None
        tokens = requests.split()
        # Empty set is intentional only when the exact word --empty is entered.
        if tokens == ["--empty"]:
            tokens = []
        elif not tokens:
            raise SkillError("Enter NAME@VERSION selections or --empty.")
        data = resolve(registry, tokens)
        write_json(data, output)
        return data

    def verify(self, selection):
        desired = load_package_lock(selection.desired)
        targets = list(TARGETS) if selection.target == "both" else [selection.target]
        return verify_packages(desired, selection.project, targets)


def build_window(root):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root.title("AgentForge — Package Manager")
    root.geometry("960x700")
    root.minsize(660, 540)
    session = Session()
    content = ttk.Frame(root, padding=20)
    content.pack(fill="both", expand=True)
    content.columnconfigure(1, weight=1)
    content.rowconfigure(9, weight=1)
    ttk.Label(content, text="AgentForge", font=("TkDefaultFont", 21, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
    ttk.Label(content, text="Review a local registry and lock before writing to a project. No skills run.").grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 12))
    fields = {name: tk.StringVar() for name in ("registry", "project", "desired", "previous", "requests")}
    target = tk.StringVar(value="both")

    def pick(key, directory=False):
        value = filedialog.askdirectory(parent=root) if directory else filedialog.askopenfilename(parent=root, filetypes=[("JSON locks", "*.json"), ("All files", "*")])
        if value:
            fields[key].set(value)

    for row, (key, label, directory) in enumerate((("registry","Local registry",True), ("project","Project directory",True),
                                                   ("desired","Desired lock",False), ("previous","Previous lock (optional)",False)), 2):
        ttk.Label(content, text=label).grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(content, textvariable=fields[key]).grid(row=row, column=1, sticky="ew", padx=10)
        ttk.Button(content, text="Browse…", command=lambda k=key, d=directory: pick(k,d)).grid(row=row, column=2)
    ttk.Label(content, text="New lock requests").grid(row=6, column=0, sticky="w")
    ttk.Entry(content, textvariable=fields["requests"]).grid(row=6, column=1, sticky="ew", padx=10)
    ttk.Label(content, text="Target").grid(row=7, column=0, sticky="w", pady=4)
    ttk.Combobox(content, textvariable=target, values=("both","codex","claude"), state="readonly").grid(row=7, column=1, sticky="w", padx=10)
    status = tk.StringVar(value="Choose paths, then preview the proposed changes.")
    ttk.Label(content, textvariable=status, wraplength=680).grid(row=10, column=0, columnspan=3, sticky="ew", pady=(10,0))
    report_frame = ttk.Frame(content)
    report_frame.grid(row=9, column=0, columnspan=3, sticky="nsew")
    report = tk.Text(report_frame, wrap="none", height=15, state="disabled", font="TkFixedFont")
    scroll_y = ttk.Scrollbar(report_frame, orient="vertical", command=report.yview)
    scroll_x = ttk.Scrollbar(report_frame, orient="horizontal", command=report.xview)
    report.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
    scroll_y.pack(side="right", fill="y")
    scroll_x.pack(side="bottom", fill="x")
    report.pack(fill="both", expand=True)

    def show(data, message):
        report.configure(state="normal")
        report.delete("1.0","end")
        report.insert("1.0", json.dumps(data, indent=2, ensure_ascii=True))
        report.configure(state="disabled")
        status.set(message)

    def required(key):
        value = fields[key].get().strip()
        if not value:
            raise SkillError("Choose " + key + " first.")
        return Path(value).expanduser().absolute()

    def selection():
        return Selection(required("registry"), required("project"), required("desired"),
                         required("previous") if fields["previous"].get().strip() else None, target.get())

    buttons = ttk.Frame(content)
    buttons.grid(row=8, column=0, columnspan=3, sticky="ew", pady=12)
    apply_button = ttk.Button(buttons, text="Apply reviewed plan", state="disabled")
    def reset(*_):
        session.approved = None
        apply_button.configure(state="disabled")
    for variable in (*fields.values(), target):
        variable.trace_add("write", reset)

    def guard(action):
        try:
            action()
        except (SkillError, OSError, ValueError) as exc:
            reset()
            status.set("Error: " + str(exc))
            messagebox.showerror("AgentForge", str(exc), parent=root)

    def create():
        registry = required("registry")
        output = filedialog.asksaveasfilename(parent=root, defaultextension=".json", filetypes=[("JSON locks","*.json")])
        if output:
            data = session.create_lock(registry, fields["requests"].get(), Path(output))
            fields["desired"].set(output)
            show(data, "New lock created. Review its contents and source before previewing.")

    def preview():
        data = session.preview(selection())
        show(data, "Preview only. Review the paths and changes; applying may retain backups.")
        apply_button.configure(state="normal")

    def apply():
        chosen = selection()
        if not messagebox.askyesno("Apply reviewed plan?", "Write the reviewed changes to this project? Existing modified or unmanaged skills are refused. Backups may be retained.", parent=root):
            return
        result = session.apply(chosen)
        apply_button.configure(state="disabled")
        show(result, "Applied. Verify the result before recording the new lock as last applied.")

    def verify():
        show(session.verify(selection()), "Integrity snapshot: hashes do not prove that a skill is safe.")

    ttk.Button(content, text="Create new lock…", command=lambda: guard(create)).grid(row=6, column=2)
    ttk.Button(buttons, text="Preview changes", command=lambda: guard(preview)).pack(side="left", padx=(0,8))
    apply_button.configure(command=lambda: guard(apply))
    apply_button.pack(side="left", padx=(0,8))
    ttk.Button(buttons, text="Verify installed", command=lambda: guard(verify)).pack(side="left")
    return session


def launch():
    try:
        import tkinter as tk
    except ImportError as exc:
        raise SkillError("The graphical interface requires Python with Tk support.") from exc
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise SkillError("A graphical desktop with Tk is required.") from exc
    build_window(root)
    root.mainloop()
    return 0
