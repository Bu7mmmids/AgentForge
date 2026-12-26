"""Read-only package integrity verification and HTML output."""

from __future__ import annotations

import html
from collections.abc import Iterable
from pathlib import Path

from .types import (
    PackageSet,
    PackageStatus,
)
from .workspace import compare, destination


def verify_packages(
    packages: PackageSet, project: Path, targets: Iterable[str]
) -> list[PackageStatus]:
    result: list[PackageStatus] = []
    for target in targets:
        # Validate even an empty package inventory.
        destination(project, target, "")
        for name, entry in sorted(packages.items()):
            dest = destination(project, target, name)
            result.append(
                {
                    "name": name,
                    "version": entry["version"],
                    "target": target,
                    **compare(entry["files"], dest),
                }
            )
    return result


def dashboard(result: list[PackageStatus], output: Path) -> None:
    """Write a read-only offline HTML status report with escaped values."""

    def esc(value: object) -> str:
        return html.escape(str(value), quote=True)

    rows = "".join(
        "<tr><td>"
        + esc(item["name"])
        + "</td><td>"
        + esc(item["version"])
        + "</td><td>"
        + esc(item["target"])
        + "</td><td><span class='status "
        + esc(item["status"])
        + "'>"
        + esc(item["status"])
        + "</span></td><td>"
        + str(len(item["added"]) + len(item["removed"]) + len(item["changed"]))
        + "</td></tr>"
        for item in result
    )
    total = len(result)
    matching = sum(item["status"] == "identical" for item in result)
    doc = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AgentForge package status</title><style>
:root{color-scheme:light dark;--bg:#f4f6fa;--fg:#182235;--panel:#fff;--muted:#526177;--line:#dae0e8}
@media(prefers-color-scheme:dark){:root{--bg:#111827;--fg:#eef2f8;--panel:#1a2537;--muted:#a9b6c9;--line:#39465a}}
*{box-sizing:border-box}body{font:16px system-ui,sans-serif;margin:0;color:var(--fg);background:var(--bg)}
main{max-width:1000px;margin:auto;padding:40px 24px}h1{margin:0 0 8px;font-size:2rem}p{color:var(--muted)}
.summary{display:flex;gap:16px;flex-wrap:wrap;margin:24px 0}.metric{flex:1;min-width:130px;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:20px}
.metric strong{display:block;font-size:1.8rem;margin-top:8px}.table{overflow:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:14px 18px;border-bottom:1px solid var(--line);white-space:nowrap}
th{font-size:.85rem;color:var(--muted)}.status{font-weight:600}.identical{color:#16834b}.drift,.missing{color:#c66b13}
</style><main><h1>AgentForge</h1><p>Package integrity · offline snapshot</p>"""
    doc += f"<div class='summary'><div class='metric'>Checked entries<strong>{total}</strong></div><div class='metric'>Matching<strong>{matching}</strong></div><div class='metric'>Missing or changed<strong>{total - matching}</strong></div></div>"
    doc += (
        "<div class='table'><table><thead><tr><th>Skill</th><th>Version</th><th>Target</th><th>Status</th><th>Differences</th></tr></thead><tbody>"
        + rows
        + "</tbody></table></div>"
    )
    doc += "<p>Only reviewed lock entries are checked. Matching hashes do not prove that skill instructions are safe. This report does not execute or change skills.</p></main></html>"
    with output.open("xb") as handle:
        handle.write(doc.encode("utf-8"))
