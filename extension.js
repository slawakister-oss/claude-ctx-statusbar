const vscode = require('vscode');
const { exec } = require('child_process');
const os = require('os');
const path = require('path');

let item;
let timer;

function resolveScript(p) {
  if (!p) return p;
  if (p.startsWith('~')) return path.join(os.homedir(), p.slice(1));
  return p;
}

function activate(context) {
  item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  item.tooltip = 'Claude context usage — from the active session transcript. Click for full breakdown via /context in chat.';
  item.text = '$(pulse) ctx …';
  item.show();

  const refresh = () => {
    const cfg = vscode.workspace.getConfiguration('claudeCtx');
    const script = resolveScript(cfg.get('script') || '~/.claude/status_lines/ctx_statusbar.py');
    const folder =
      vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders.length
        ? vscode.workspace.workspaceFolders[0].uri.fsPath
        : os.homedir();

    // Pass the workspace folder both as cwd and as argv[1] so the probe maps to
    // the right ~/.claude/projects/<encoded> transcript folder.
    exec(
      `python3 ${JSON.stringify(script)} ${JSON.stringify(folder)}`,
      { cwd: folder, timeout: 4000 },
      (err, stdout) => {
        if (err) {
          item.text = '$(pulse) ctx ?';
          return;
        }
        const out = (stdout || '').trim();
        item.text = out || '$(pulse) ctx ?';
      }
    );
  };

  refresh();
  const seconds = vscode.workspace.getConfiguration('claudeCtx').get('intervalSeconds') || 5;
  timer = setInterval(refresh, Math.max(1, seconds) * 1000);

  context.subscriptions.push(item, { dispose: () => clearInterval(timer) });
}

function deactivate() {
  if (timer) clearInterval(timer);
}

module.exports = { activate, deactivate };
