"""Human-readable summaries of reviewed package reports, independent of Tk."""

from __future__ import annotations


def summarize(data: object) -> str:
    if isinstance(data, dict) and isinstance(data.get("changes"), list):
        changes = data["changes"]
        lines = ["Applied changes" if data.get("applied") else "Preview — no project writes", ""]
        for item in changes:
            lines.append(f"{item['action'].upper()}  {item['name']}  [{item['target']}]")
            lines.append(f"  {item['path']}")
        if not changes:
            lines.append("No changes.")
        if data.get("backup"):
            lines.append(f"Recovery files retained: {data['backup']}")
        return "\n".join(lines)
    if isinstance(data, dict) and isinstance(data.get("packages"), dict):
        lines = ["Reviewed lock selection", ""]
        for name, item in data["packages"].items():
            lines.append(f"{name} @ {item['version']} ({len(item['files'])} files)")
        return "\n".join(lines + ["", "Review the full JSON and trusted source before applying."])
    if isinstance(data, list):
        lines = ["Installed integrity", ""]
        for item in data:
            lines.append(f"{item['status'].upper()}  {item['name']}  [{item['target']}]")
            for key in ("added", "removed", "changed"):
                if item.get(key):
                    lines.append(f"  {key}: {', '.join(item[key])}")
        return "\n".join(lines + ["", "Integrity does not establish source trust."])
    return "See the JSON details for this result."
