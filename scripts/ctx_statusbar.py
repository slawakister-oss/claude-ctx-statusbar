#!/usr/bin/env python3
"""
Context-usage probe for the VS Code status bar.

The VS Code Claude Code extension does NOT invoke the statusLine command, so we
cannot get live context % from it directly. Instead we read the transcript of
the *active* session and compute occupancy from the last assistant `usage` block.

Output (one short line to stdout), e.g.:
    $(pulse) ctx 8% · 79k/1M

Designed to be polled every few seconds by a "command in status bar" VS Code
extension. cwd is expected to be the workspace folder (the extension runs it there).
"""
import json
import os
import re
import sys
from pathlib import Path

PROJECTS = Path.home() / ".claude" / "projects"
SETTINGS = Path.home() / ".claude" / "settings.json"


def context_window_size() -> int:
    """1,000,000 for an [1m] model, else 200,000. Read from settings.json."""
    try:
        model = json.loads(SETTINGS.read_text()).get("model", "")
        if "1m" in str(model).lower():
            return 1_000_000
    except Exception:
        pass
    return 200_000


def transcript_dir() -> Path | None:
    """Map the workspace dir to its ~/.claude/projects/<encoded> folder.

    Workspace dir = argv[1] if given (passed by the VS Code extension), else cwd.
    """
    base = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].strip() else os.getcwd()
    enc = re.sub(r"[^A-Za-z0-9]", "-", base)
    d = PROJECTS / enc
    if d.is_dir():
        return d
    # Fallback: whole projects tree (newest jsonl wins below)
    return PROJECTS if PROJECTS.is_dir() else None


def newest_transcript(d: Path) -> Path | None:
    files = list(d.glob("*.jsonl")) if d.name != "projects" else list(d.glob("*/*.jsonl"))
    if not files:
        return None
    return max(files, key=lambda f: f.stat().st_mtime)


def last_usage(path: Path) -> dict | None:
    """Scan from the end for the last line carrying a usage object."""
    try:
        lines = path.read_text(errors="replace").splitlines()
    except Exception:
        return None
    for line in reversed(lines):
        if '"usage"' not in line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        usage = (obj.get("message") or {}).get("usage") or obj.get("usage")
        if isinstance(usage, dict) and "input_tokens" in usage:
            return usage
    return None


def main():
    d = transcript_dir()
    if not d:
        print("ctx ?")
        return
    t = newest_transcript(d)
    if not t:
        print("ctx ?")
        return
    usage = last_usage(t)
    if not usage:
        print("ctx ?")
        return

    ctx = (
        (usage.get("input_tokens") or 0)
        + (usage.get("cache_creation_input_tokens") or 0)
        + (usage.get("cache_read_input_tokens") or 0)
    )
    window = context_window_size()
    pct = round(ctx / window * 100) if window else 0

    # Compact human number for the used side
    if ctx >= 1000:
        used = f"{ctx / 1000:.0f}k"
    else:
        used = str(ctx)
    win_lbl = "1M" if window >= 1_000_000 else f"{window // 1000}k"

    # Codicon (rendered by extensions that support $(icon) syntax; harmless text otherwise)
    print(f"$(pulse) ctx {pct}% · {used}/{win_lbl}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("ctx ?")
