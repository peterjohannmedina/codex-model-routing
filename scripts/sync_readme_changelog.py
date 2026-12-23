"""Mirror the first dated release in CHANGELOG.md into the README."""
from datetime import date
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- latest-release:start -->"
END = "<!-- latest-release:end -->"


def render(readme, changelog):
    if readme.count(START) != 1 or readme.count(END) != 1:
        raise ValueError("Expected one README release block")
    prefix, rest = readme.split(START)
    _, suffix = rest.split(END)
    release = re.search(
        r"^## (\d{4}\.\d{2}\.\d{2})\.\d+(?: — (.+))?$", changelog, re.MULTILINE
    )
    if not release:
        raise ValueError("Expected a release heading like ## 2026.12.14.1 — Hybrid Routing v0.1.0")
    stamp = date.fromisoformat(release[1].replace(".", "-"))
    title = f" — {release[2]}" if release[2] else ""
    notes = changelog[release.end():].split("\n## ", 1)[0].strip()
    if not notes.startswith("- ") or START in notes or END in notes:
        raise ValueError("Expected release bullets")
    return f"{prefix}{START}\n### {stamp}{title}\n\n{notes}\n{END}{suffix}"


if __name__ == "__main__":
    path = ROOT / "README.md"
    original = path.read_text(encoding="utf-8")
    updated = render(original, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    if updated != original:
        path.write_text(updated, encoding="utf-8")
