"""
Graph builder — produces nodes/edges for project visualization.

Three layers combined into one graph:
  1. Files (sized by change frequency, colored by hot/cold)
  2. Developers (linked to files they own + files they've touched)
  3. Commits (linked to files they changed)
"""
import json
import logging
from collections import Counter
from typing import Any
from app.config import settings
from app.database import get_db
from app.models.analysis import CommitAnalysis

logger = logging.getLogger(__name__)


def build_graph(repo_path: str, limit: int = 200) -> dict[str, Any]:
    """Build a complete project graph from analyzed commits and config."""
    db_path = settings.get_db_path(repo_path)
    project_cfg = settings.get_project_config(repo_path)
    project_name = project_cfg.get("project_name", "Project")
    team = project_cfg.get("team", [])

    nodes: list[dict] = []
    edges: list[dict] = []
    seen_node_ids: set[str] = set()

    file_change_count: Counter[str] = Counter()
    file_breaking_count: Counter[str] = Counter()
    file_authors: dict[str, set[str]] = {}
    dev_files: dict[str, set[str]] = {}
    dev_commits: dict[str, int] = Counter()
    dev_breaking: dict[str, int] = Counter()
    change_type_counts: Counter[str] = Counter()

    def add_node(node: dict) -> None:
        if node["id"] in seen_node_ids:
            return
        seen_node_ids.add(node["id"])
        nodes.append(node)

    with get_db(db_path) as db:
        analyses = (
            db.query(CommitAnalysis)
            .filter_by(repo_path=repo_path)
            .order_by(CommitAnalysis.created_at.desc())
            .limit(limit)
            .all()
        )

        for a in analyses:
            files = json.loads(a.changed_files or "[]")
            if not files:
                continue
            change_type_counts[a.change_type or "OTHER"] += 1

            for f in files:
                file_change_count[f] += 1
                if a.is_breaking:
                    file_breaking_count[f] += 1
                file_authors.setdefault(f, set()).add(a.author_email)

            dev_files.setdefault(a.author_email, set()).update(files)
            dev_commits[a.author_email] += 1
            if a.is_breaking:
                dev_breaking[a.author_email] += 1

            # Commit node
            commit_id = f"commit:{a.commit_sha}"
            add_node({
                "id": commit_id,
                "label": a.commit_sha[:7],
                "title": _commit_tooltip(a),
                "group": "commit",
                "shape": "dot",
                "size": min(8 + a.impact_score, 30),
                "color": _commit_color(a),
                "data": {
                    "type": "commit",
                    "sha": a.commit_sha,
                    "summary": a.summary,
                    "author": a.author_name,
                    "is_breaking": a.is_breaking,
                    "change_type": a.change_type,
                    "impact_score": a.impact_score,
                },
            })

            # Edges from commit to its files (cap to first 5 to keep graph readable)
            for f in files[:5]:
                edges.append({
                    "from": commit_id,
                    "to": f"file:{f}",
                    "color": {"color": "#cccccc", "opacity": 0.4},
                    "width": 0.5,
                    "arrows": "to",
                })

    # File nodes
    for f, count in file_change_count.most_common():
        add_node({
            "id": f"file:{f}",
            "label": _short_path(f),
            "title": f"{f}\n{count} change(s), {file_breaking_count.get(f, 0)} breaking\n"
                     f"Authors: {len(file_authors.get(f, set()))}",
            "group": "file",
            "shape": "box",
            "size": min(15 + count * 2, 50),
            "color": _file_color(count, file_breaking_count.get(f, 0)),
            "data": {
                "type": "file",
                "path": f,
                "changes": count,
                "breaking_changes": file_breaking_count.get(f, 0),
                "authors": list(file_authors.get(f, set())),
            },
        })

    # Developer nodes (from analyzed commits)
    team_emails = {t.get("email"): t for t in team}
    all_devs = set(dev_files.keys()) | set(team_emails.keys())

    for email in all_devs:
        if not email:
            continue
        team_info = team_emails.get(email, {})
        dev_id = f"dev:{email}"
        commits_n = dev_commits.get(email, 0)
        breaking_n = dev_breaking.get(email, 0)
        files_touched = list(dev_files.get(email, set()))
        modules = team_info.get("modules", [])

        add_node({
            "id": dev_id,
            "label": team_info.get("name", email.split("@")[0]),
            "title": f"{email}\n{commits_n} commit(s), {breaking_n} breaking\n"
                     f"Modules: {', '.join(modules) if modules else 'unspecified'}",
            "group": "developer",
            "shape": "diamond",
            "size": max(20, min(20 + commits_n * 2, 50)),
            "color": "#9b59b6",
            "data": {
                "type": "developer",
                "email": email,
                "name": team_info.get("name", email),
                "commits": commits_n,
                "breaking_changes": breaking_n,
                "modules": modules,
                "files_touched": len(files_touched),
            },
        })

        # Edges: developer -> files they touched (most touched first, capped)
        file_touch_count: Counter[str] = Counter()
        # rebuild per-dev count
        with get_db(db_path) as db:
            recent = (
                db.query(CommitAnalysis)
                .filter_by(repo_path=repo_path, author_email=email)
                .order_by(CommitAnalysis.created_at.desc())
                .limit(50)
                .all()
            )
            for a in recent:
                for f in json.loads(a.changed_files or "[]"):
                    file_touch_count[f] += 1

        for f, n in file_touch_count.most_common(8):
            edges.append({
                "from": dev_id,
                "to": f"file:{f}",
                "color": {"color": "#9b59b6", "opacity": 0.5},
                "width": min(1 + n / 2, 4),
                "label": str(n) if n > 3 else "",
                "font": {"size": 9, "color": "#9b59b6"},
            })

        # Module ownership (logical edge — module name doesn't have to match file exactly)
        for mod in modules:
            for f in file_change_count:
                if mod.lower() in f.lower():
                    edges.append({
                        "from": dev_id,
                        "to": f"file:{f}",
                        "color": {"color": "#2ecc71", "opacity": 0.3},
                        "width": 0.7,
                        "dashes": True,
                    })

    return {
        "project_name": project_name,
        "stats": {
            "total_commits": sum(dev_commits.values()),
            "total_files": len(file_change_count),
            "total_developers": len([d for d in all_devs if d]),
            "breaking_total": sum(dev_breaking.values()),
            "change_types": dict(change_type_counts),
            "top_files": [
                {"file": f, "changes": c} for f, c in file_change_count.most_common(10)
            ],
            "top_authors": [
                {"email": e, "name": team_emails.get(e, {}).get("name", e), "commits": c}
                for e, c in dev_commits.most_common(10)
            ],
        },
        "nodes": nodes,
        "edges": edges,
    }


def _short_path(path: str, max_len: int = 28) -> str:
    if len(path) <= max_len:
        return path
    parts = path.split("/")
    if len(parts) >= 2:
        return f".../{parts[-2]}/{parts[-1]}"[:max_len]
    return path[-max_len:]


def _commit_tooltip(a: CommitAnalysis) -> str:
    bits = [
        f"{a.commit_sha[:8]} — {a.author_name}",
        f"{a.change_type or 'OTHER'} (impact {a.impact_score:.1f}/10)",
    ]
    if a.is_breaking:
        bits.append("⚠ BREAKING CHANGE")
    if a.summary:
        bits.append("")
        bits.append(a.summary[:200])
    return "\n".join(bits)


def _commit_color(a: CommitAnalysis) -> dict:
    if a.is_breaking:
        return {"background": "#ff4444", "border": "#990000"}
    colors = {
        "API_CHANGE": "#e74c3c",
        "SCHEMA_CHANGE": "#e67e22",
        "FEATURE": "#2ecc71",
        "BUG_FIX": "#9b59b6",
        "REFACTOR": "#95a5a6",
        "CONFIG_CHANGE": "#f39c12",
        "DEPENDENCY_CHANGE": "#1abc9c",
        "SECURITY": "#c0392b",
        "TEST": "#7f8c8d",
        "DOCS": "#bdc3c7",
    }
    bg = colors.get(a.change_type or "", "#3498db")
    return {"background": bg, "border": bg}


def _file_color(changes: int, breaking: int) -> dict:
    if breaking > 0:
        return {"background": "#ffcdd2", "border": "#c62828"}
    if changes >= 10:
        return {"background": "#fff3cd", "border": "#f39c12"}
    if changes >= 5:
        return {"background": "#d4edda", "border": "#28a745"}
    return {"background": "#e3f2fd", "border": "#1976d2"}
