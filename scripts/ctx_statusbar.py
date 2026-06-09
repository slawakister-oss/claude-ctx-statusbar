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


# Tail read window. The data we need (last usage block / last timestamp) sits in
# the final few KB of a transcript, so reading only the tail keeps the probe
# cheap when polled every few seconds over several candidate files. But a single
# JSONL line can be multi-MB (a large tool result), so if the small tail yields
# no match we retry with progressively larger windows up to MAX_SCAN_BYTES — this
# guarantees correctness without ever reading an unbounded amount blindly.
TAIL_BYTES = 262_144          # 256 KB — fast path, covers the normal case
MAX_SCAN_BYTES = 8_388_608    # 8 MB — hard cap for the retry


def tail_lines(path: Path, max_bytes: int) -> tuple[list[str], bool]:
    """(lines from the file tail, whole_file_read).

    Reads at most max_bytes from the end. The first line is dropped when we
    seeked past the file start (it may be truncated). whole_file_read is True
    when max_bytes covered the entire file (so there is nothing more to gain by
    retrying with a bigger window).
    """
    try:
        size = path.stat().st_size
        seeked = size > max_bytes
        with path.open("rb") as f:
            if seeked:
                f.seek(size - max_bytes)
            chunk = f.read()
    except Exception:
        return [], True
    lines = chunk.decode("utf-8", errors="replace").splitlines()
    if seeked and lines:
        lines = lines[1:]  # first line may be partial
    return lines, not seeked


def scan_back(path: Path, match):
    """Scan transcript lines newest-first, returning match(line) for the first
    line where it is truthy. Reads the tail first, then expands the window
    (handling multi-MB lines) up to MAX_SCAN_BYTES before giving up.
    """
    window = TAIL_BYTES
    while True:
        lines, whole = tail_lines(path, window)
        for line in reversed(lines):
            result = match(line)
            if result:
                return result
        if whole or window >= MAX_SCAN_BYTES:
            return None
        window = min(window * 8, MAX_SCAN_BYTES)


def last_content_ts(path: Path) -> str:
    """Newest conversation timestamp in a transcript.

    Returns the largest ISO8601 `timestamp` found on a *content* line (a real
    user/assistant turn carries one). Returns "" if none.

    Why not file mtime: Claude Code rewrites trailing metadata records
    (`ai-title`, `mode`, `last-prompt`) — which have NO timestamp — whenever an
    OLD session is merely opened/viewed in the editor. That bumps the file's
    mtime to "now" without adding any conversation, so an mtime ranking would
    pick a stale session and report its (irrelevant) final occupancy. The last
    real turn's timestamp is the same notion of "active" that /context uses.

    Turns are appended in order, so the last timestamped line is the newest one.
    """
    def match(line):
        if '"timestamp"' not in line:
            return None
        try:
            ts = json.loads(line).get("timestamp")
        except Exception:
            return None
        return ts if isinstance(ts, str) and ts else None

    return scan_back(path, match) or ""


def newest_transcript(d: Path) -> Path | None:
    """The transcript of the *active* session that actually has usage data.

    Rank by the newest real conversation timestamp (see last_content_ts), NOT by
    file mtime. We first shortlist by mtime to bound the work (the active session
    is always recently written), then among the shortlist pick the file with the
    newest last turn that ALSO carries a usage block.

    Requiring a usage block matters at the edge: a just-started session has a
    user prompt (newest content timestamp) but no assistant `usage` yet. Picking
    it blindly would blank the bar (`ctx ?`) for a few seconds even though the
    session it superseded still holds the real current occupancy.
    """
    files = list(d.glob("*.jsonl")) if d.name != "projects" else list(d.glob("*/*.jsonl"))
    if not files:
        return None
    # Shortlist the most-recently-written files (cheap mtime sort) so we only
    # parse a handful, then rank those by actual content recency.
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    shortlist = files[:8]
    # Prefer the most-recent-content transcript that has a usage block.
    with_usage = [f for f in shortlist if last_usage(f) is not None]
    if with_usage:
        return max(with_usage, key=last_content_ts)
    # No usage anywhere in the shortlist: fall back to newest content, else mtime.
    best = max(shortlist, key=last_content_ts)
    return best if last_content_ts(best) else shortlist[0]


def last_usage(path: Path) -> dict | None:
    """Last line carrying a usage object with input_tokens, scanned newest-first."""
    def match(line):
        if '"usage"' not in line:
            return None
        try:
            obj = json.loads(line)
        except Exception:
            return None
        usage = (obj.get("message") or {}).get("usage") or obj.get("usage")
        if isinstance(usage, dict) and "input_tokens" in usage:
            return usage
        return None

    return scan_back(path, match)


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
