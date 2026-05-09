"""
Security scanning endpoints — called by git hooks and the CLI.
"""
import json
import logging
from fastapi import APIRouter
from pydantic import BaseModel

from app.config import settings
from app.database import get_db
from app.models.analysis import SecurityFinding
from app.services import git_service, security_service

router = APIRouter(tags=["security"])
logger = logging.getLogger(__name__)


class PrePushScanRequest(BaseModel):
    range_spec: str    # e.g. "abc123..HEAD"
    repo_path: str


class RepoScanRequest(BaseModel):
    repo_path: str
    severity_threshold: str = "HIGH"


class StagedScanRequest(BaseModel):
    repo_path: str


@router.post("/scan/pre-push")
async def scan_pre_push(body: PrePushScanRequest):
    """
    Called by pre-push hook. Scans all commits being pushed for secrets.
    Returns 'safe': false if secrets found above threshold — hook will block the push.
    """
    shas = git_service.get_commits_in_range(body.range_spec, body.repo_path)
    all_findings: list[security_service.Finding] = []

    for sha in shas:
        diff = git_service.get_commit_diff(sha, body.repo_path)
        if diff:
            findings = security_service.scan_diff(diff, commit_sha=sha)
            all_findings.extend(findings)

    blocking = security_service.filter_by_severity(all_findings, "HIGH")

    # Persist findings to DB
    if all_findings:
        db_path = settings.get_db_path(body.repo_path)
        with get_db(db_path) as db:
            for f in all_findings:
                db.add(SecurityFinding(
                    repo_path=body.repo_path,
                    commit_sha=f.commit_sha,
                    file_path=f.file,
                    line_number=f.line,
                    severity=f.severity,
                    finding_type=f.finding_type,
                    preview=f.preview,
                ))

    return {
        "safe": len(blocking) == 0,
        "secrets_found": len(blocking),
        "total_findings": len(all_findings),
        "report": security_service.format_findings_report(blocking),
        "secrets": [
            {
                "severity": f.severity,
                "type": f.finding_type,
                "file": f.file,
                "line": f.line,
                "preview": f.preview,
                "commit": f.commit_sha,
            }
            for f in blocking
        ],
    }


@router.post("/scan/staged")
async def scan_staged(body: StagedScanRequest):
    """Scan currently staged (not yet committed) files for secrets."""
    diff = git_service.get_staged_diff(body.repo_path)
    findings = security_service.scan_diff(diff)
    blocking = security_service.filter_by_severity(findings, "HIGH")
    return {
        "safe": len(blocking) == 0,
        "secrets_found": len(blocking),
        "report": security_service.format_findings_report(blocking),
        "secrets": [
            {"severity": f.severity, "type": f.finding_type, "file": f.file, "line": f.line, "preview": f.preview}
            for f in blocking
        ],
    }


@router.post("/scan/repo")
async def scan_repo(body: RepoScanRequest):
    """Full repository scan — checks every tracked file."""
    tracked = git_service.get_all_tracked_files(body.repo_path)
    all_findings = security_service.scan_repo(body.repo_path, tracked)
    filtered = security_service.filter_by_severity(all_findings, body.severity_threshold)

    # Group by file
    by_file: dict[str, list] = {}
    for f in filtered:
        by_file.setdefault(f.file, []).append({
            "severity": f.severity,
            "type": f.finding_type,
            "line": f.line,
            "preview": f.preview,
        })

    return {
        "total_files_scanned": len(tracked),
        "files_with_issues": len(by_file),
        "total_findings": len(filtered),
        "safe": len(filtered) == 0,
        "report": security_service.format_findings_report(filtered),
        "by_file": by_file,
    }


@router.get("/scan/history/{repo_path:path}")
async def get_finding_history(repo_path: str):
    """Get historical security findings for this repo."""
    db_path = settings.get_db_path(repo_path)
    with get_db(db_path) as db:
        findings = (
            db.query(SecurityFinding)
            .filter_by(repo_path=repo_path, resolved=False)
            .order_by(SecurityFinding.created_at.desc())
            .limit(100)
            .all()
        )
    return {
        "findings": [
            {
                "id": f.id,
                "file": f.file_path,
                "line": f.line_number,
                "severity": f.severity,
                "type": f.finding_type,
                "preview": f.preview,
                "commit": f.commit_sha,
                "created_at": f.created_at.isoformat(),
            }
            for f in findings
        ]
    }
