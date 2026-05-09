"""
Analysis endpoint — called by git hooks (post-commit, post-merge).
Processes commits synchronously since hooks run asynchronously anyway.
"""
import json
import logging
import uuid
from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel

from app.config import settings
from app.database import get_db
from app.models.analysis import CommitAnalysis
from app.services import git_service, ai_service, vector_service

router = APIRouter(tags=["analysis"])
logger = logging.getLogger(__name__)


class AnalyzeRequest(BaseModel):
    sha: str
    repo_path: str


class AnalyzeRangeRequest(BaseModel):
    """Used by post-merge hook to process multiple new commits at once."""
    range_spec: str   # e.g. "abc123..HEAD" or "ORIG_HEAD..HEAD"
    repo_path: str


@router.post("/analyze")
async def analyze_commit(body: AnalyzeRequest, background: BackgroundTasks):
    """
    Called by post-commit hook. Returns immediately so git isn't blocked.
    Analysis runs in the background.
    """
    background.add_task(_run_analysis, body.sha, body.repo_path)
    return {"status": "queued", "sha": body.sha[:8]}


@router.post("/analyze-range")
async def analyze_range(body: AnalyzeRangeRequest, background: BackgroundTasks):
    """
    Called by post-merge hook after git pull.
    Processes all new commits from teammates.
    """
    shas = git_service.get_commits_in_range(body.range_spec, body.repo_path)
    for sha in shas:
        background.add_task(_run_analysis, sha, body.repo_path)
    return {"status": "queued", "commits": len(shas)}


async def _run_analysis(sha: str, repo_path: str) -> None:
    db_path = settings.get_db_path(repo_path)
    vector_dir = settings.get_vector_dir(repo_path)

    # Check if already processed
    with get_db(db_path) as db:
        existing = db.query(CommitAnalysis).filter_by(commit_sha=sha).first()
        if existing:
            logger.debug(f"Commit {sha[:8]} already analyzed")
            return

    info = git_service.get_commit_info(sha, repo_path)
    if not info.get("sha"):
        logger.warning(f"Could not get commit info for {sha[:8]}")
        return

    diff = git_service.get_commit_diff(sha, repo_path)
    changed_files = git_service.get_changed_files(sha, repo_path)
    branch = git_service.get_current_branch(repo_path)

    logger.info(f"Analyzing commit {sha[:8]} by {info.get('name')} ({len(changed_files)} files)")

    analysis = await ai_service.analyze_commit(
        commit_sha=sha,
        author_name=info.get("name", ""),
        author_email=info.get("email", ""),
        branch=branch,
        commit_message=info.get("message", ""),
        changed_files=changed_files,
        diff_text=diff,
    )

    analysis_id = str(uuid.uuid4())

    with get_db(db_path) as db:
        record = CommitAnalysis(
            id=analysis_id,
            repo_path=repo_path,
            commit_sha=sha,
            author_email=info.get("email", ""),
            author_name=info.get("name", ""),
            commit_message=info.get("message", ""),
            branch=branch,
            summary=analysis.get("summary"),
            change_type=analysis.get("change_type"),
            is_breaking=analysis.get("is_breaking", False),
            impact_score=analysis.get("impact_score", 0.0),
            affected_areas=json.dumps(analysis.get("affected_areas", [])),
            migration_notes=analysis.get("migration_notes"),
            api_changes=json.dumps(analysis.get("api_changes", [])),
            tags=json.dumps(analysis.get("tags", [])),
            changed_files=json.dumps(changed_files),
            change_events=json.dumps(analysis.get("change_events", [])),
        )
        db.add(record)

    vector_service.store(
        vector_dir=vector_dir,
        analysis_id=analysis_id,
        commit_sha=sha,
        author_email=info.get("email", ""),
        branch=branch,
        changed_files=changed_files,
        analysis={**analysis, "commit_message": info.get("message", "")},
    )

    if analysis.get("is_breaking"):
        logger.warning(
            f"⚠️  BREAKING CHANGE detected in {sha[:8]}: {analysis.get('summary', '')[:100]}"
        )

    logger.info(
        f"✅ Analyzed {sha[:8]}: {analysis.get('change_type')} "
        f"(impact={analysis.get('impact_score', 0):.1f}/10)"
    )
