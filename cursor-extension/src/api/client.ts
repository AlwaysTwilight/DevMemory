/**
 * DevMemory API client — talks to the local daemon on localhost:8765.
 * No internet requests — all data stays on your machine.
 */
import * as vscode from 'vscode';

const DAEMON_URL = 'http://127.0.0.1:8765';

function getRepoPath(): string {
  const folders = vscode.workspace.workspaceFolders;
  if (!folders || folders.length === 0) return '';
  return folders[0].uri.fsPath;
}

async function apiFetch<T>(apiPath: string, options?: RequestInit): Promise<T> {
  const url = `${DAEMON_URL}${apiPath}`;
  const response = await fetch(url, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`DevMemory daemon error ${response.status}: ${text}`);
  }
  return response.json() as Promise<T>;
}

export async function getFileContext(filePath: string) {
  const repoPath = getRepoPath();
  const relative = filePath.startsWith(repoPath)
    ? filePath.slice(repoPath.length + 1).replace(/\\/g, '/')
    : filePath;
  const params = new URLSearchParams({ repo_path: repoPath, file_path: relative });
  return apiFetch<any>(`/context/file?${params.toString()}`);
}

export async function getDeveloperContext(email: string) {
  const repoPath = getRepoPath();
  const params = new URLSearchParams({ repo_path: repoPath, email });
  return apiFetch<any>(`/context/developer?${params}`);
}

export async function getRecentChanges(limit = 20) {
  const repoPath = getRepoPath();
  const params = new URLSearchParams({ repo_path: repoPath, limit: String(limit) });
  return apiFetch<any[]>(`/context/recent?${params}`);
}

export async function searchChanges(query: string) {
  const repoPath = getRepoPath();
  const result = await apiFetch<{ results: any[]; total: number }>('/context/search', {
    method: 'POST',
    body: JSON.stringify({ query, repo_path: repoPath, limit: 10 }),
  });
  return result.results;
}

export async function getDaemonHealth() {
  try {
    return await apiFetch<any>('/health');
  } catch {
    return null;
  }
}

export async function getStatus() {
  const repoPath = getRepoPath();
  const params = new URLSearchParams({ repo_path: repoPath });
  return apiFetch<any>(`/context/status?${params}`);
}

export async function scanRepo() {
  const repoPath = getRepoPath();
  return apiFetch<any>('/scan/repo', {
    method: 'POST',
    body: JSON.stringify({ repo_path: repoPath }),
  });
}

export async function scanStaged() {
  const repoPath = getRepoPath();
  return apiFetch<any>('/scan/staged', {
    method: 'POST',
    body: JSON.stringify({ repo_path: repoPath }),
  });
}
