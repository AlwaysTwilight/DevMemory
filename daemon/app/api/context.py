"""
Context query endpoints — the IDE extension calls these.
All data comes from local SQLite + ChromaDB.
"""
import json
import logging
import uuid
from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.config import settings
from app.database import get_db
from app.models.analysis import CommitAnalysis
from app.services import vector_service

router = APIRouter(tags=["context"])
logger = logging.getLogger(__name__)


def _parse_analysis(a: CommitAnalysis) -> dict:
    return {
        "id": a.id,
        "commit_sha": a.commit_sha,
        "author_name": a.author_name,
        "author_email": a.author_email,
        "commit_message": a.commit_message,
        "branch": a.branch,
        "summary": a.summary,
        "change_type": a.change_type,
        "is_breaking": a.is_breaking,
        "impact_score": a.impact_score,
        "affected_areas": json.loads(a.affected_areas or "[]"),
        "migration_notes": a.migration_notes,
        "api_changes": json.loads(a.api_changes or "[]"),
        "tags": json.loads(a.tags or "[]"),
        "changed_files": json.loads(a.changed_files or "[]"),
        "change_events": json.loads(a.change_events or "[]"),
        "created_at": a.created_at.isoformat(),
    }


@router.get("/context/file")
async def get_file_context(
    repo_path: str,
    file_path: str,
    limit: int = Query(default=10, le=50),
):
    """Recent commits that changed this file + related semantic changes."""
    db_path = settings.get_db_path(repo_path)
    vector_dir = settings.get_vector_dir(repo_path)

    with get_db(db_path) as db:
        # Direct hits — commits that changed this exact file
        all_analyses = (
            db.query(CommitAnalysis)
            .filter_by(repo_path=repo_path)
            .order_by(CommitAnalysis.created_at.desc())
            .limit(200)
            .all()
        )
        direct = [
            _parse_analysis(a) for a in all_analyses
            if file_path in json.loads(a.changed_files or "[]")
        ][:limit]

    # Semantic: commits that may relate (different files but similar change area)
    similar = vector_service.search(
        vector_dir=vector_dir,
        query=file_path,
        limit=limit,
        file_filter=None,
    )
    seen = {a["commit_sha"] for a in direct}
    related_shas = [s["commit_sha"] for s in similar if s["commit_sha"] not in seen]

    related = []
    if related_shas:
        with get_db(db_path) as db:
            for sha in related_shas[:5]:
                a = db.query(CommitAnalysis).filter_by(commit_sha=sha).first()
                if a:
                    related.append(_parse_analysis(a))

    return {
        "file_path": file_path,
        "repo_path": repo_path,
        "recent_changes": direct,
        "related_changes": related,
    }


@router.get("/context/developer")
async def get_developer_context(
    repo_path: str,
    email: str,
    limit: int = Query(default=20, le=50),
):
    """
    Changes relevant to a specific developer based on their registered modules.
    Also returns breaking changes from anyone else.
    """
    db_path = settings.get_db_path(repo_path)
    vector_dir = settings.get_vector_dir(repo_path)
    project_cfg = settings.get_project_config(repo_path)
    me_cfg = settings.get_developer_config(repo_path)

    # Find modules this developer owns
    modules: list[str] = []
    if me_cfg:
        modules = me_cfg.get("modules", [])
    else:
        team = project_cfg.get("team", [])
        for member in team:
            if member.get("email") == email:
                modules = member.get("modules", [])
                break

    with get_db(db_path) as db:
        all_analyses = (
            db.query(CommitAnalysis)
            .filter_by(repo_path=repo_path)
            .order_by(CommitAnalysis.created_at.desc())
            .limit(100)
            .all()
        )

    scored = []
    for a in all_analyses:
        if a.author_email == email:
            continue  # skip own commits
        score = 0.0
        files = json.loads(a.changed_files or "[]")
        areas = json.loads(a.affected_areas or "[]")
        for f in files:
            for m in modules:
                if m.lower() in f.lower():
                    score += 0.5
        for area in areas:
            for m in modules:
                if m.lower() in area.lower():
                    score += 0.3
        if a.is_breaking:
            score += 2.0
        scored.append((score, a))

    scored.sort(key=lambda x: (-x[0], -x[1].impact_score))

    relevant = [_parse_analysis(a) for _, a in scored if _ > 0][:limit]
    breaking = [_parse_analysis(a) for _, a in scored if a.is_breaking]

    # Semantic boost: search by module keywords too
    if modules:
        similar = vector_service.search(
            vector_dir=vector_dir, query=" ".join(modules[:5]), limit=5
        )
        existing_shas = {r["commit_sha"] for r in relevant}
        with get_db(db_path) as db:
            for hit in similar:
                if hit["commit_sha"] not in existing_shas:
                    a = db.query(CommitAnalysis).filter_by(commit_sha=hit["commit_sha"]).first()
                    if a and a.author_email != email:
                        relevant.append(_parse_analysis(a))

    return {
        "developer_email": email,
        "repo_path": repo_path,
        "owned_modules": modules,
        "relevant_changes": relevant[:limit],
        "breaking_changes": breaking,
        "migration_needed": [a["migration_notes"] for a in breaking if a.get("migration_notes")],
    }


@router.get("/context/recent")
async def get_recent(
    repo_path: str,
    limit: int = Query(default=20, le=50),
    branch: str | None = None,
):
    """Most recent analyzed commits."""
    db_path = settings.get_db_path(repo_path)
    with get_db(db_path) as db:
        q = (
            db.query(CommitAnalysis)
            .filter_by(repo_path=repo_path)
            .order_by(CommitAnalysis.created_at.desc())
        )
        if branch:
            q = q.filter_by(branch=branch)
        analyses = q.limit(limit).all()
    return [_parse_analysis(a) for a in analyses]


class SearchRequest(BaseModel):
    query: str
    repo_path: str
    limit: int = 10


@router.post("/context/search")
async def semantic_search(body: SearchRequest):
    """Semantic search across all analyzed commits."""
    db_path = settings.get_db_path(body.repo_path)
    vector_dir = settings.get_vector_dir(body.repo_path)

    hits = vector_service.search(vector_dir=vector_dir, query=body.query, limit=body.limit)

    results = []
    with get_db(db_path) as db:
        for hit in hits:
            a = db.query(CommitAnalysis).filter_by(commit_sha=hit["commit_sha"]).first()
            if a:
                results.append(_parse_analysis(a))

    return {"query": body.query, "results": results, "total": len(results)}


@router.get("/context/status")
async def get_status(repo_path: str):
    """How many commits have been analyzed for this repo."""
    db_path = settings.get_db_path(repo_path)
    with get_db(db_path) as db:
        total = db.query(CommitAnalysis).filter_by(repo_path=repo_path).count()
        breaking = db.query(CommitAnalysis).filter_by(repo_path=repo_path, is_breaking=True).count()
    return {
        "repo_path": repo_path,
        "total_analyzed": total,
        "breaking_changes": breaking,
        "daemon": "running",
    }
