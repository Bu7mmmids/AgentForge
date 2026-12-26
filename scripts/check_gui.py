"""Build the actual graphical window under a real Tk display, without user files."""
import tkinter as tk
from agentforge.gui import build_window

root = tk.Tk()
try:
    build_window(root)
    root.update_idletasks()
    root.update()
    assert root.title() == "AgentForge — Package Manager"
    assert root.winfo_width() >= 660
    print("Tk desktop window rendered successfully")
finally:
    root.destroy()
