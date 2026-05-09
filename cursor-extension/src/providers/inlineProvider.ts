import * as vscode from 'vscode';
import * as api from '../api/client';

export class DevMemoryCodeLensProvider implements vscode.CodeLensProvider {
  private _onChange = new vscode.EventEmitter<void>();
  public readonly onDidChangeCodeLenses = this._onChange.event;
  private cache = new Map<string, any[]>();

  async provideCodeLenses(document: vscode.TextDocument): Promise<vscode.CodeLens[]> {
    const filePath = document.uri.fsPath;
    let events = this.cache.get(filePath);

    if (!events) {
      try {
        const ctx = await api.getFileContext(filePath);
        events = (ctx.recent_changes || []).flatMap((a: any) => a.change_events || []);
        this.cache.set(filePath, events);
      } catch {
        return [];
      }
    }

    const lenses: vscode.CodeLens[] = [];
    const lines = document.getText().split('\n');

    for (const event of events || []) {
      if (!event.element_name) continue;
      const lineIndex = lines.findIndex(
        (l) =>
          l.includes(`def ${event.element_name}`) ||
          l.includes(`function ${event.element_name}`) ||
          l.includes(`${event.element_name}(`)
      );
      if (lineIndex === -1) continue;
      const breaking = event.is_breaking ? ' ⚠️ BREAKING' : '';
      lenses.push(
        new vscode.CodeLens(new vscode.Range(lineIndex, 0, lineIndex, 0), {
          title: `🧠 ${event.event_type}${breaking} — ${(event.description || '').slice(0, 55)}`,
          command: 'devmemory.showFileContext',
          tooltip: event.description,
        })
      );
    }
    return lenses;
  }

  invalidate(filePath?: string): void {
    if (filePath) this.cache.delete(filePath);
    else this.cache.clear();
    this._onChange.fire();
  }
}
