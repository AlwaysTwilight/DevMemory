"""
Security scanner — detects secrets, API keys, tokens, and credentials
in git diffs and file content BEFORE they leave your machine.

Runs in the pre-push hook to block accidental secret exposure.
Also available as a full repo scan command.
"""
import re
import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# (severity, human_name, regex_pattern)
# Patterns are ordered from most specific (CRITICAL) to least (MEDIUM)
SECRET_PATTERNS: list[tuple[str, str, str]] = [
    # ── AI Provider Keys ──────────────────────────────────────────────
    ("CRITICAL", "Anthropic API Key",
     r'sk-ant-api\d+-[A-Za-z0-9_\-]{93}'),
    ("CRITICAL", "OpenAI API Key",
     r'sk-[A-Za-z0-9]{48}'),
    ("CRITICAL", "OpenAI Project Key",
     r'sk-proj-[A-Za-z0-9_\-]{43}'),

    # ── Cloud Providers ───────────────────────────────────────────────
    ("CRITICAL", "AWS Access Key ID",
     r'(?:A3T[A-Z0-9]|AKIA|AGPA|AIDA|AROA|AIPA|ANPA|ANVA|ASIA)[A-Z0-9]{16}'),
    ("CRITICAL", "AWS Secret Access Key",
     r'(?i)aws.{0,20}(?:secret|key).{0,20}[=:]\s*["\']?([A-Za-z0-9+/]{40})["\']?'),
    ("CRITICAL", "GCP Service Account JSON",
     r'"type"\s*:\s*"service_account"'),
    ("HIGH", "GCP API Key",
     r'AIza[A-Za-z0-9_\-]{35}'),
    ("HIGH", "Azure Connection String",
     r'DefaultEndpointsProtocol=https;AccountName=[^;]+;AccountKey=[A-Za-z0-9+/=]+'),

    # ── Source Control ────────────────────────────────────────────────
    ("CRITICAL", "GitHub Personal Access Token",
     r'ghp_[A-Za-z0-9]{36}'),
    ("CRITICAL", "GitHub OAuth Token",
     r'gho_[A-Za-z0-9]{36}'),
    ("CRITICAL", "GitHub App Token",
     r'ghs_[A-Za-z0-9]{36}'),
    ("CRITICAL", "GitHub Fine-Grained Token",
     r'github_pat_[A-Za-z0-9_]{82}'),
    ("CRITICAL", "GitLab Personal Access Token",
     r'glpat-[A-Za-z0-9_\-]{20}'),

    # ── Private Keys ──────────────────────────────────────────────────
    ("CRITICAL", "RSA Private Key",
     r'-----BEGIN RSA PRIVATE KEY-----'),
    ("CRITICAL", "EC Private Key",
     r'-----BEGIN EC PRIVATE KEY-----'),
    ("CRITICAL", "OpenSSH Private Key",
     r'-----BEGIN OPENSSH PRIVATE KEY-----'),
    ("CRITICAL", "PGP Private Key",
     r'-----BEGIN PGP PRIVATE KEY BLOCK-----'),

    # ── Payment / SaaS ────────────────────────────────────────────────
    ("CRITICAL", "Stripe Secret Key",
     r'sk_live_[A-Za-z0-9]{24,}'),
    ("HIGH", "Stripe Test Key",
     r'sk_test_[A-Za-z0-9]{24,}'),
    ("HIGH", "SendGrid API Key",
     r'SG\.[A-Za-z0-9_\-]{22}\.[A-Za-z0-9_\-]{43}'),
    ("HIGH", "Slack Bot Token",
     r'xoxb-[A-Za-z0-9\-]+'),
    ("HIGH", "Slack User Token",
     r'xoxp-[A-Za-z0-9\-]+'),
    ("HIGH", "Twilio Auth Token",
     r'SK[A-Za-z0-9]{32}'),
    ("HIGH", "Mailgun API Key",
     r'key-[A-Za-z0-9]{32}'),

    # ── Database Connection Strings ───────────────────────────────────
    ("HIGH", "PostgreSQL Connection String",
     r'postgresql://[^:]+:[^@]{8,}@'),
    ("HIGH", "MySQL Connection String",
     r'mysql://[^:]+:[^@]{8,}@'),
    ("HIGH", "MongoDB Connection String",
     r'mongodb(?:\+srv)?://[^:]+:[^@]{8,}@'),
    ("HIGH", "Redis Connection String with Password",
     r'redis://:[^@]{8,}@'),

    # ── Generic Patterns ──────────────────────────────────────────────
    ("HIGH", "Hardcoded Password",
     r'(?i)(?:^|[^a-z])(?:password|passwd|pwd)\s*[:=]\s*["\']([^"\'$\s]{8,})["\']'),
    ("HIGH", "Hardcoded Secret",
     r'(?i)(?:^|[^a-z])(?:secret_key|secret)\s*[:=]\s*["\']([^"\'$\s]{16,})["\']'),
    ("MEDIUM", "Hardcoded API Token",
     r'(?i)(?:^|[^a-z])(?:api_key|api_token|access_token|auth_token)\s*[:=]\s*["\']([^"\'$\s]{16,})["\']'),
    ("MEDIUM", "JWT Token",
     r'eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+'),
]

# Extensions to skip (binary, compiled, generated)
SKIP_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".webp",
    ".mp3", ".mp4", ".mov", ".avi", ".woff", ".woff2", ".ttf",
    ".pyc", ".pyo", ".pyd", ".class", ".jar", ".war", ".exe",
    ".dll", ".so", ".dylib", ".lock", ".sum",
    ".min.js", ".min.css",
}

# Files that typically contain secrets intentionally and should be warned but not blocked
SENSITIVE_FILENAMES = {
    ".env", ".env.local", ".env.production", ".env.staging",
    "secrets.json", "credentials.json", "service-account.json",
    ".netrc", ".npmrc", ".pypirc",
}

# Files to never scan (contain example/template values)
SKIP_FILENAMES = {
    ".env.example", ".env.template", ".env.sample",
    "README.md", "readme.md", "SETUP.md",
}


@dataclass
class Finding:
    severity: str
    finding_type: str
    file: str
    line: int
    preview: str  # redacted — shows pattern type but NOT the actual secret
    commit_sha: str | None = None


def _redact(match_text: str) -> str:
    """Replace middle of a secret with asterisks, preserving type prefix."""
    if len(match_text) <= 8:
        return "****"
    return match_text[:4] + "*" * (len(match_text) - 8) + match_text[-4:]


def scan_text(
    content: str,
    source: str = "<text>",
    commit_sha: str | None = None,
    is_diff: bool = False,
) -> list[Finding]:
    """
    Scan text for secrets. If is_diff=True, only scans added lines (+ prefix).
    Returns list of Finding objects with redacted previews.
    """
    findings: list[Finding] = []

    if Path(source).name in SKIP_FILENAMES:
        return findings

    ext = "".join(Path(source).suffixes).lower()
    if ext in SKIP_EXTENSIONS:
        return findings

    lines = content.split("\n")
    for line_num, line in enumerate(lines, start=1):
        # In diff mode, only scan added lines
        if is_diff:
            if not line.startswith("+") or line.startswith("+++"):
                continue
            line = line[1:]  # strip the leading +

        for severity, name, pattern in SECRET_PATTERNS:
            try:
                for match in re.finditer(pattern, line):
                    matched = match.group(0)
                    redacted = _redact(matched)
                    findings.append(
                        Finding(
                            severity=severity,
                            finding_type=name,
                            file=source,
                            line=line_num,
                            preview=f"{line[:match.start()].strip()[:30]}[{name}: {redacted}]",
                            commit_sha=commit_sha,
                        )
                    )
            except re.error:
                continue

    return findings


def scan_diff(diff_text: str, commit_sha: str | None = None) -> list[Finding]:
    """Scan a unified diff for secrets in added lines."""
    findings: list[Finding] = []
    current_file = "<unknown>"
    file_lines: list[str] = []

    for line in diff_text.split("\n"):
        if line.startswith("diff --git"):
            # Save findings from previous file
            if file_lines:
                findings.extend(
                    scan_text("\n".join(file_lines), current_file, commit_sha, is_diff=True)
                )
            file_lines = []
            # Extract file name: "diff --git a/foo.py b/foo.py"
            parts = line.split(" b/")
            current_file = parts[-1] if parts else "<unknown>"
        else:
            file_lines.append(line)

    if file_lines:
        findings.extend(
            scan_text("\n".join(file_lines), current_file, commit_sha, is_diff=True)
        )

    return findings


def scan_file(file_path: str, repo_root: str) -> list[Finding]:
    """Scan a single file on disk."""
    full_path = Path(repo_root) / file_path
    if not full_path.exists() or not full_path.is_file():
        return []
    try:
        content = full_path.read_text(errors="ignore")
        return scan_text(content, file_path)
    except Exception:
        return []


def scan_repo(repo_root: str, tracked_files: list[str]) -> list[Finding]:
    """Full repository scan — checks every tracked file."""
    all_findings: list[Finding] = []
    for file_path in tracked_files:
        findings = scan_file(file_path, repo_root)
        all_findings.extend(findings)
    return all_findings


def filter_by_severity(
    findings: list[Finding],
    threshold: str = "HIGH",
) -> list[Finding]:
    order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    max_level = order.get(threshold, 1)
    return [f for f in findings if order.get(f.severity, 3) <= max_level]


def format_findings_report(findings: list[Finding]) -> str:
    if not findings:
        return "✅ No secrets detected."

    lines = [f"⛔ {len(findings)} potential secret(s) found:\n"]
    by_severity: dict[str, list[Finding]] = {}
    for f in findings:
        by_severity.setdefault(f.severity, []).append(f)

    for severity in ("CRITICAL", "HIGH", "MEDIUM"):
        for finding in by_severity.get(severity, []):
            lines.append(
                f"  [{severity}] {finding.finding_type}\n"
                f"    File: {finding.file}:{finding.line}\n"
                f"    {finding.preview}\n"
            )

    lines.append(
        "\nRemove the secrets and use environment variables instead.\n"
        "To bypass this check (NOT recommended): git push --no-verify"
    )
    return "\n".join(lines)
