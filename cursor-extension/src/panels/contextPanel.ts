import * as vscode from 'vscode';
import { CommitAnalysis, FileContextResponse, DeveloperContextResponse } from '../types';

function impactColor(score: number): string {
  if (score >= 7) return '#ff4444';
  if (score >= 4) return '#ff9900';
  return '#44bb44';
}

function changeTypeBadge(type: string | null): string {
  const colors: Record<string, string> = {
    API_CHANGE: '#e74c3c',
    SCHEMA_CHANGE: '#e67e22',
    LOGIC_CHANGE: '#3498db',
    FEATURE: '#2ecc71',
    BUG_FIX: '#9b59b6',
    REFACTOR: '#95a5a6',
    CONFIG_CHANGE: '#f39c12',
    DEPENDENCY_CHANGE: '#1abc9c',
    SECURITY: '#c0392b',
  };
  const color = colors[type || ''] || '#7f8c8d';
  return `<span style="background:${color};color:#fff;padding:2px 6px;border-radius:3px;font-size:11px;font-weight:bold;">${type || 'CHANGE'}</span>`;
}

function renderCommit(analysis: CommitAnalysis): string {
  const breaking = analysis.is_breaking
    ? `<div style="background:#ff4444;color:#fff;padding:4px 8px;border-radius:3px;margin:6px 0;font-size:12px;font-weight:bold;">⚠️ BREAKING CHANGE</div>`
    : '';

  const migration = analysis.migration_notes
    ? `<div style="background:#fff3cd;border:1px solid #ffc107;padding:6px 8px;border-radius:3px;margin:6px 0;font-size:12px;">
        <strong>Migration needed:</strong> ${analysis.migration_notes}
       </div>`
    : '';

  const apiChanges = analysis.api_changes?.length
    ? `<div style="margin-top:6px;">
        <strong>API Changes:</strong>
        ${analysis.api_changes.map(c =>
          `<div style="font-size:11px;margin:4px 0;padding:4px;background:#f8f9fa;border-radius:2px;">
            <code>${c.endpoint}</code>: ${c.change}
          </div>`
        ).join('')}
       </div>`
    : '';

  const files = analysis.changed_files?.slice(0, 5).map(f =>
    `<div style="font-size:11px;color:#666;margin:2px 0;">📄 ${f}</div>`
  ).join('') || '';

  const moreFiles = (analysis.changed_files?.length || 0) > 5
    ? `<div style="font-size:11px;color:#999;">+${analysis.changed_files.length - 5} more files</div>`
    : '';

  return `
    <div style="border:1px solid #ddd;border-radius:6px;padding:10px;margin:8px 0;background:#fff;">
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
        ${changeTypeBadge(analysis.change_type)}
        <span style="font-size:12px;color:#999;">${analysis.author_name} · ${new Date(analysis.created_at).toLocaleDateString()}</span>
        <span style="margin-left:auto;font-size:11px;color:${impactColor(analysis.impact_score)};">Impact: ${analysis.impact_score.toFixed(1)}/10</span>
      </div>
      ${breaking}
      <p style="margin:4px 0;font-size:13px;">${analysis.summary || analysis.commit_message}</p>
      ${migration}
      ${apiChanges}
      <details style="margin-top:6px;">
        <summary style="cursor:pointer;font-size:12px;color:#666;">Changed files (${analysis.changed_files?.length || 0})</summary>
        <div style="margin-top:4px;">${files}${moreFiles}</div>
      </details>
      <div style="font-size:11px;color:#999;margin-top:6px;font-family:monospace;">
        ${analysis.commit_sha.slice(0, 8)} · ${analysis.branch}
      </div>
    </div>
  `;
}

function renderFileContext(ctx: FileContextResponse): string {
  const recentHtml = ctx.recent_changes.length
    ? ctx.recent_changes.map(renderCommit).join('')
    : '<p style="color:#999;font-size:13px;">No recent changes to this file.</p>';

  const relatedHtml = ctx.related_changes.length
    ? `<h3 style="font-size:13px;margin:16px 0 8px;">Changes to dependencies</h3>
       ${ctx.related_changes.map(renderCommit).join('')}`
    : '';

  const dependentsHtml = ctx.dependents_affected.length
    ? `<div style="background:#fff3e0;border:1px solid #ff9800;padding:8px;border-radius:4px;margin:8px 0;">
        <strong style="font-size:12px;">Files that depend on this:</strong>
        ${ctx.dependents_affected.slice(0, 5).map(f =>
          `<div style="font-size:11px;color:#666;margin:2px 0;">📄 ${f}</div>`
        ).join('')}
       </div>`
    : '';

  return `
    <h2 style="font-size:14px;margin:0 0 8px;">Recent changes to this file</h2>
    ${dependentsHtml}
    ${recentHtml}
    ${relatedHtml}
  `;
}

function renderDeveloperContext(ctx: DeveloperContextResponse): string {
  const breakingHtml = ctx.breaking_changes.length
    ? `<div style="background:#ffebee;border:1px solid #ff4444;padding:8px;border-radius:4px;margin-bottom:12px;">
        <strong style="font-size:13px;color:#c62828;">⚠️ ${ctx.breaking_changes.length} breaking change(s) need your attention</strong>
        ${ctx.migration_needed.map(m =>
          `<p style="font-size:12px;margin:4px 0;">${m}</p>`
        ).join('')}
       </div>`
    : '';

  const relevantHtml = ctx.relevant_changes.length
    ? ctx.relevant_changes.map(renderCommit).join('')
    : '<p style="color:#999;font-size:13px;">No relevant changes from teammates.</p>';

  return `
    <h2 style="font-size:14px;margin:0 0 8px;">Changes relevant to your work</h2>
    ${breakingHtml}
    ${relevantHtml}
  `;
}

export class ContextPanel {
  public static currentPanel: ContextPanel | undefined;
  private readonly panel: vscode.WebviewPanel;
  private disposables: vscode.Disposable[] = [];

  static createOrShow(_extensionUri?: vscode.Uri): ContextPanel {
    const column = vscode.window.activeTextEditor
      ? vscode.ViewColumn.Beside
      : vscode.ViewColumn.One;

    if (ContextPanel.currentPanel) {
      ContextPanel.currentPanel.panel.reveal(column);
      return ContextPanel.currentPanel;
    }

    const panel = vscode.window.createWebviewPanel(
      'devmemory',
      'DevMemory',
      column,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
      }
    );

    ContextPanel.currentPanel = new ContextPanel(panel, extensionUri);
    return ContextPanel.currentPanel;
  }

  private constructor(panel: vscode.WebviewPanel, extensionUri: vscode.Uri) {
    this.panel = panel;
    this.panel.onDidDispose(() => this.dispose(), null, this.disposables);
    this._showLoading();
  }

  showFileContext(ctx: FileContextResponse): void {
    this.panel.title = `DevMemory — ${ctx.file_path.split('/').pop()}`;
    this.panel.webview.html = this._wrapHtml(renderFileContext(ctx));
  }

  showDeveloperContext(ctx: DeveloperContextResponse): void {
    this.panel.title = 'DevMemory — My Feed';
    this.panel.webview.html = this._wrapHtml(renderDeveloperContext(ctx));
  }

  showCommits(commits: CommitAnalysis[], title: string): void {
    this.panel.title = `DevMemory — ${title}`;
    const html = commits.length
      ? commits.map(renderCommit).join('')
      : '<p style="color:#999;font-size:13px;">No results found.</p>';
    this.panel.webview.html = this._wrapHtml(html);
  }

  showSecurityReport(result: any): void {
    this.panel.title = 'DevMemory — Security Scan';
    const safe = result.safe;
    const bg = safe ? '#e8f5e9' : '#ffebee';
    const icon = safe ? '✅' : '⛔';
    const byFile: Record<string, any[]> = result.by_file || {};

    const filesHtml = Object.entries(byFile).map(([file, findings]) =>
      `<div style="margin:8px 0;padding:8px;background:#fff;border:1px solid #ddd;border-radius:4px;">
        <strong style="font-size:12px;">📄 ${file}</strong>
        ${(findings as any[]).map(f =>
          `<div style="margin:4px 0;font-size:11px;">
            <span style="background:${f.severity === 'CRITICAL' ? '#c62828' : '#e65100'};color:#fff;padding:1px 5px;border-radius:2px;">${f.severity}</span>
            ${f.type} — line ${f.line}<br>
            <code style="font-size:10px;color:#666;">${f.preview}</code>
          </div>`
        ).join('')}
       </div>`
    ).join('');

    const html = `
      <div style="background:${bg};padding:12px;border-radius:6px;margin-bottom:12px;">
        <strong style="font-size:14px;">${icon} ${safe ? 'No secrets detected' : `${result.total_findings} issue(s) found`}</strong>
        <div style="font-size:12px;margin-top:4px;">Scanned ${result.total_files_scanned} files</div>
      </div>
      ${!safe ? filesHtml : '<p style="color:#666;font-size:13px;">Your repository looks clean. No hardcoded secrets or API keys were found.</p>'}
    `;
    this.panel.webview.html = this._wrapHtml(html);
  }

  showNotification(msg: string, isBreaking: boolean): void {
    const bg = isBreaking ? '#ffebee' : '#e8f5e9';
    const border = isBreaking ? '#ff4444' : '#4caf50';
    const banner = `<div style="background:${bg};border:1px solid ${border};padding:12px;border-radius:6px;margin-bottom:12px;">
      ${isBreaking ? '⚠️' : '🔔'} ${msg}
    </div>`;
    this.panel.webview.html = this._wrapHtml(banner + (this.panel.webview.html || ''));
  }

  private _showLoading(): void {
    this.panel.webview.html = this._wrapHtml(
      '<p style="color:#999;text-align:center;margin-top:40px;">Loading context...</p>'
    );
  }

  private _wrapHtml(content: string): string {
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1.0">
  <title>DevMemory</title>
  <style>
    body {
      font-family: var(--vscode-font-family, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif);
      font-size: 13px;
      line-height: 1.5;
      color: var(--vscode-foreground, #333);
      background: var(--vscode-editor-background, #f5f5f5);
      padding: 12px 16px;
      margin: 0;
    }
    a { color: var(--vscode-textLink-foreground, #0070c1); }
    code {
      font-family: var(--vscode-editor-font-family, monospace);
      font-size: 11px;
      background: #f0f0f0;
      padding: 1px 4px;
      border-radius: 2px;
    }
    details summary:hover { opacity: 0.8; }
    * { box-sizing: border-box; }
  </style>
</head>
<body>
  <div id="devmemory-header" style="display:flex;align-items:center;margin-bottom:12px;padding-bottom:8px;border-bottom:1px solid #ddd;">
    <strong style="font-size:15px;">🧠 DevMemory</strong>
    <span style="margin-left:auto;font-size:11px;color:#999;">AI Engineering Intelligence</span>
  </div>
  ${content}
</body>
</html>`;
  }

  dispose(): void {
    ContextPanel.currentPanel = undefined;
    this.panel.dispose();
    this.disposables.forEach((d) => d.dispose());
    this.disposables = [];
  }
}
