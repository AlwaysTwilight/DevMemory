/**
 * DevMemory VSCode/Cursor Extension
 *
 * Talks to the local daemon on localhost:8765.
 * No configuration needed — just install and it works.
 *
 * Features:
 * - Shows what teammates changed in currently open files (auto, on file open)
 * - Personal feed: changes relevant to your modules
 * - Security scan of the repo
 * - Code Lens hints on changed functions
 */
import * as vscode from 'vscode';
import { ContextPanel } from './panels/contextPanel';
import { DevMemoryCodeLensProvider } from './providers/inlineProvider';
import * as api from './api/client';

let codeLensProvider: DevMemoryCodeLensProvider;
let statusBarItem: vscode.StatusBarItem;
let heartbeatTimer: ReturnType<typeof setInterval> | null = null;

function updateStatus(text: string, tooltip?: string, color?: vscode.ThemeColor): void {
  statusBarItem.text = `🧠 ${text}`;
  statusBarItem.tooltip = tooltip || 'DevMemory — click for your feed';
  statusBarItem.backgroundColor = color;
}

async function checkDaemon(): Promise<boolean> {
  const health = await api.getDaemonHealth();
  if (!health) {
    updateStatus('offline', 'DevMemory daemon not running. Run: devmemory start', new vscode.ThemeColor('statusBarItem.warningBackground'));
    return false;
  }
  if (!health.ai_configured) {
    updateStatus('no AI key', 'Set ANTHROPIC_API_KEY env var and restart daemon', new vscode.ThemeColor('statusBarItem.warningBackground'));
  }
  return true;
}

async function showFileContext(): Promise<void> {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage('Open a file first.');
    return;
  }
  const panel = ContextPanel.createOrShow();
  updateStatus('Loading...');
  try {
    const ctx = await api.getFileContext(editor.document.uri.fsPath);
    panel.showFileContext(ctx);
    const count = (ctx.recent_changes?.length || 0) + (ctx.related_changes?.length || 0);
    updateStatus(`${count} changes`, `${count} changes for ${editor.document.fileName.split(/[\\/]/).pop()}`);
  } catch (e) {
    vscode.window.showErrorMessage(`DevMemory: ${(e as Error).message}`);
    updateStatus('error');
  }
}

async function showDeveloperFeed(): Promise<void> {
  const panel = ContextPanel.createOrShow();
  updateStatus('Loading feed...');
  try {
    const cfg = vscode.workspace.getConfiguration('devmemory');
    const email = cfg.get<string>('developerEmail', '');
    if (!email) {
      vscode.window.showWarningMessage(
        'Set devmemory.developerEmail in settings, or run: devmemory setup-me'
      );
      return;
    }
    const ctx = await api.getDeveloperContext(email);
    panel.showDeveloperContext(ctx);
    const breaking = ctx.breaking_changes?.length || 0;
    updateStatus(
      breaking ? `⚠️ ${breaking} breaking` : `${ctx.relevant_changes?.length || 0} changes`,
      undefined,
      breaking ? new vscode.ThemeColor('statusBarItem.warningBackground') : undefined
    );
  } catch (e) {
    vscode.window.showErrorMessage(`DevMemory: ${(e as Error).message}`);
    updateStatus('error');
  }
}

async function showRecentChanges(): Promise<void> {
  const panel = ContextPanel.createOrShow();
  updateStatus('Loading...');
  try {
    const commits = await api.getRecentChanges(20);
    panel.showCommits(commits, 'Recent Team Activity');
    updateStatus(`${commits.length} recent`);
  } catch (e) {
    vscode.window.showErrorMessage(`DevMemory: ${(e as Error).message}`);
    updateStatus('error');
  }
}

async function searchChanges(): Promise<void> {
  const query = await vscode.window.showInputBox({
    placeHolder: 'e.g. "auth API change", "user schema", "breaking"',
    prompt: 'DevMemory: Semantic Search',
  });
  if (!query) return;
  const panel = ContextPanel.createOrShow();
  updateStatus('Searching...');
  try {
    const results = await api.searchChanges(query);
    panel.showCommits(results, `Search: "${query}"`);
    updateStatus(`${results.length} results`);
  } catch (e) {
    vscode.window.showErrorMessage(`DevMemory: ${(e as Error).message}`);
    updateStatus('error');
  }
}

async function runSecurityScan(): Promise<void> {
  const panel = ContextPanel.createOrShow();
  updateStatus('Scanning...');
  try {
    const result = await api.scanRepo();
    panel.showSecurityReport(result);
    if (result.safe) {
      updateStatus('✅ No secrets');
    } else {
      updateStatus(
        `⛔ ${result.total_findings} secrets!`,
        'Security issues found — see DevMemory panel',
        new vscode.ThemeColor('statusBarItem.errorBackground')
      );
      vscode.window.showWarningMessage(
        `DevMemory: Found ${result.total_findings} potential secret(s) in the repo. See panel for details.`,
        'View Details'
      );
    }
  } catch (e) {
    vscode.window.showErrorMessage(`DevMemory: ${(e as Error).message}`);
    updateStatus('error');
  }
}

export function activate(context: vscode.ExtensionContext): void {
  // Status bar
  statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  statusBarItem.command = 'devmemory.showFeed';
  statusBarItem.show();
  updateStatus('DevMemory');
  context.subscriptions.push(statusBarItem);

  // Code Lens (inline hints on changed functions)
  codeLensProvider = new DevMemoryCodeLensProvider();
  context.subscriptions.push(
    vscode.languages.registerCodeLensProvider(
      ['python', 'javascript', 'typescript', 'typescriptreact', 'javascriptreact', 'go', 'java', 'rust', 'ruby'],
      codeLensProvider
    )
  );

  // Check daemon on startup
  checkDaemon().then((ok) => {
    if (ok) updateStatus('Ready');
  });

  // Heartbeat — re-check daemon every 60s
  heartbeatTimer = setInterval(() => checkDaemon(), 60_000);

  // Commands
  context.subscriptions.push(
    vscode.commands.registerCommand('devmemory.showFileContext', showFileContext),
    vscode.commands.registerCommand('devmemory.showFeed', showDeveloperFeed),
    vscode.commands.registerCommand('devmemory.showRecent', showRecentChanges),
    vscode.commands.registerCommand('devmemory.search', searchChanges),
    vscode.commands.registerCommand('devmemory.securityScan', runSecurityScan),
    vscode.commands.registerCommand('devmemory.visualize', () => {
      const folders = vscode.workspace.workspaceFolders;
      if (!folders) { vscode.window.showWarningMessage('Open a folder first.'); return; }
      const url = `http://127.0.0.1:8765/visualize?repo_path=${encodeURIComponent(folders[0].uri.fsPath)}`;
      vscode.env.openExternal(vscode.Uri.parse(url));
    }),
  );

  // Auto-show context when file changes (if panel is open)
  context.subscriptions.push(
    vscode.window.onDidChangeActiveTextEditor(async (editor) => {
      if (!editor) return;
      codeLensProvider.invalidate(editor.document.uri.fsPath);
      if (ContextPanel.currentPanel) {
        await showFileContext();
      }
    })
  );
}

export function deactivate(): void {
  if (heartbeatTimer) clearInterval(heartbeatTimer);
}
