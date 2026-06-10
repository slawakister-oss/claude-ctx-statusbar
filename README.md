# Claude Context Status Bar

A tiny VS Code extension that shows **live Claude Code context usage** in the bottom
status bar — handy when you work entirely in the Claude Code chat (VS Code extension or
web) and never see the terminal status line.

```
$(pulse) ctx 33% · 334k/1M
```

It refreshes every few seconds, so you always know how full the context window is before
auto-compact kicks in.

## Why this exists

The Claude Code **status line** (the configurable line at the bottom of the CLI) is a
terminal-only feature — the VS Code extension neither renders it nor even invokes the
`statusLine` command. So there is no built-in "context %" indicator when you live in the
chat UI. This extension fills that gap by reading the session transcript directly.

## How it works

1. A small Python probe (`scripts/ctx_statusbar.py`) finds the **active** session
   transcript at `~/.claude/projects/<encoded-workspace>/<session>.jsonl`
   (encoded = every non-alphanumeric char in the workspace path replaced with `-`).
2. It takes the **last assistant `usage` block** and sums
   `input_tokens + cache_creation_input_tokens + cache_read_input_tokens` — that is the
   current context-window occupancy.
3. It divides by the context window (1,000,000 for `[1m]` models, otherwise 200,000,
   read from `~/.claude/settings.json`) and prints e.g. `$(pulse) ctx 33% · 334k/1M`.
4. The extension runs that probe on an interval and shows the output in the status bar.

## Requirements

- VS Code (works over Remote-SSH; the extension is declared `workspace`-kind so the
  probe runs on the host where `~/.claude` lives)
- `python3` on that host
- Claude Code (so the `~/.claude/projects/.../*.jsonl` transcripts exist)

## Install

**1. Place the probe script**

```bash
mkdir -p ~/.claude/status_lines
cp scripts/ctx_statusbar.py ~/.claude/status_lines/ctx_statusbar.py
```

(Or put it anywhere and set `claudeCtx.script` accordingly.)

**2. Install the extension** — either option:

- **From the prebuilt VSIX:** in VS Code, Command Palette → *Extensions: Install from
  VSIX…* → pick `claude-ctx-statusbar-0.0.1.vsix`.
- **Build from source:**
  ```bash
  npx --yes @vscode/vsce package --no-dependencies
  # then install the resulting .vsix as above, or:
  code --install-extension claude-ctx-statusbar-0.0.1.vsix
  ```

**3. Reload the window** — Command Palette → *Developer: Reload Window*. The indicator
appears on the right side of the status bar.

## Settings

| Setting | Default | Description |
|---|---|---|
| `claudeCtx.script` | `~/.claude/status_lines/ctx_statusbar.py` | Path to the probe script |
| `claudeCtx.intervalSeconds` | `5` | Refresh interval, seconds |

## Caveats

- The number is a percentage of the **nominal** context window — a close approximation,
  not the exact figure. For the authoritative breakdown use `/context` in chat.
- With **multiple chat tabs** open for the same workspace, it reflects whichever produced
  the **latest** response (the most-recently-written transcript).
- Auto-compact near the limit is handled by Claude Code itself; this is display-only.

## Related

- [claude-ctx-chat-statusbar](https://github.com/natakister/claude-ctx-chat-statusbar) — a
  per-chat variant by Natalia Kister, built on this extension's idea. Instead of one number
  per workspace, it follows the focused chat tab (active tab → aiTitle → session → context %),
  so each open chat reports its own usage.

## License

MIT — see [LICENSE](LICENSE).
