"""
Local git operations using subprocess — no GitHub/GitLab API needed.
All data comes from the local git repo on disk.
"""
import subprocess
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def _run(args: list[str], cwd: str) -> str:
    try:
        result = subprocess.run(
            ["git"] + args,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=30,
        )
        return result.stdout if result.returncode == 0 else ""
    except Exception as e:
        logger.warning(f"git {args[0]} failed: {e}")
        return ""


def get_commit_diff(sha: str, repo_path: str) -> str:
    """Full unified diff for a commit."""
    return _run(["show", "-p", "--stat", sha], repo_path)


def get_commit_info(sha: str, repo_path: str) -> dict:
    """Author, message, branch for a single commit."""
    fmt = "%H%x00%ae%x00%an%x00%s%x00%D"
    raw = _run(["show", "-s", f"--format={fmt}", sha], repo_path).strip()
    parts = raw.split("\x00")
    return {
        "sha": parts[0] if len(parts) > 0 else sha,
        "email": parts[1] if len(parts) > 1 else "",
        "name": parts[2] if len(parts) > 2 else "",
        "message": parts[3] if len(parts) > 3 else "",
        "refs": parts[4] if len(parts) > 4 else "",
    }


def get_changed_files(sha: str, repo_path: str) -> list[str]:
    """List of files changed in a commit."""
    raw = _run(["show", "--name-only", "--format=", sha], repo_path)
    return [f.strip() for f in raw.strip().split("\n") if f.strip()]


def get_current_branch(repo_path: str) -> str:
    return _run(["rev-parse", "--abbrev-ref", "HEAD"], repo_path).strip() or "main"


def get_file_content_at(sha: str, file_path: str, repo_path: str) -> str:
    """Get file content at a specific commit."""
    return _run(["show", f"{sha}:{file_path}"], repo_path)


def get_file_content_before(sha: str, file_path: str, repo_path: str) -> str:
    """Get file content at the commit just before sha."""
    parent = _run(["rev-parse", f"{sha}^"], repo_path).strip()
    if not parent:
        return ""
    return get_file_content_at(parent, file_path, repo_path)


def get_commits_in_range(range_spec: str, repo_path: str) -> list[str]:
    """Get all commit SHAs in a range like 'abc123..HEAD'."""
    raw = _run(["log", "--format=%H", range_spec], repo_path)
    return [s.strip() for s in raw.strip().split("\n") if s.strip()]


def get_recent_commits(repo_path: str, limit: int = 20) -> list[dict]:
    """Get recent commits with metadata."""
    fmt = "%H%x00%ae%x00%an%x00%s"
    raw = _run(["log", f"--format={fmt}", f"-{limit}"], repo_path)
    commits = []
    for line in raw.strip().split("\n"):
        if not line.strip():
            continue
        parts = line.split("\x00")
        if len(parts) >= 4:
            commits.append({
                "sha": parts[0],
                "email": parts[1],
                "name": parts[2],
                "message": parts[3],
            })
    return commits


def get_all_tracked_files(repo_path: str) -> list[str]:
    """All files tracked by git in the repo."""
    raw = _run(["ls-files"], repo_path)
    return [f.strip() for f in raw.strip().split("\n") if f.strip()]


def get_staged_diff(repo_path: str) -> str:
    """Diff of staged (indexed) files — used for pre-commit scanning."""
    return _run(["diff", "--cached", "-p"], repo_path)


def get_diff_for_push(range_spec: str, repo_path: str) -> str:
    """All diffs for commits being pushed."""
    return _run(["log", "-p", range_spec], repo_path)


def repo_root(path: str) -> str:
    """Find the git repo root from any path inside it."""
    result = _run(["rev-parse", "--show-toplevel"], path)
    return result.strip() or path
