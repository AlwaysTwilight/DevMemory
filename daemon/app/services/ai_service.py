"""
AI analysis service — provider-agnostic.

Supports:
  - Anthropic Claude (native API with prompt caching)
  - Any OpenAI-compatible endpoint:
      OpenAI, OpenRouter, Groq, Ollama (local), LMStudio, vLLM, custom
"""
import json
import logging
import re
from typing import Any
from app.config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert software architect inside DevMemory, an AI engineering intelligence tool.

Analyze git commits and produce structured JSON describing the impact of changes on teammates.

Change types: API_CHANGE | SCHEMA_CHANGE | LOGIC_CHANGE | CONFIG_CHANGE | DEPENDENCY_CHANGE | REFACTOR | BUG_FIX | FEATURE | TEST | DOCS | SECURITY

Event types: FUNCTION_ADDED | FUNCTION_MODIFIED | FUNCTION_REMOVED | FUNCTION_SIGNATURE_CHANGED | CLASS_MODIFIED | API_ENDPOINT_ADDED | API_ENDPOINT_CHANGED | API_ENDPOINT_REMOVED | SCHEMA_CHANGED | CONFIG_CHANGED | IMPORT_CHANGED | DEPENDENCY_ADDED | DEPENDENCY_REMOVED

Rules:
- is_breaking = true ONLY when other code WILL break without changes
- impact_score 0-10: 0 = tests/docs only, 10 = breaks core shared APIs
- migration_notes: concrete steps other devs must take, or null

Respond with ONLY valid JSON. No markdown fences, no preamble, no explanation.
"""

PROMPT_TEMPLATE = """\
Analyze this git commit:

SHA: {commit_sha}
Author: {author_name} <{author_email}>
Branch: {branch}
Message: {commit_message}

Files changed: {changed_files}

Diff:
{diff_text}

Return JSON exactly matching this schema:
{{
  "summary": "2-3 sentence plain-English summary of the change and impact on teammates",
  "change_type": "one of the listed change types",
  "is_breaking": true|false,
  "impact_score": 0.0-10.0,
  "affected_areas": ["module or path likely impacted"],
  "change_events": [
    {{
      "type": "event type",
      "file": "relative file path",
      "element": "function/class name or null",
      "description": "what specifically changed",
      "before": "before value/signature or null",
      "after": "after value/signature or null",
      "is_breaking": true|false
    }}
  ],
  "api_changes": [
    {{"endpoint": "...", "change": "...", "before": "...", "after": "..."}}
  ],
  "migration_notes": "concrete steps other devs must take, or null",
  "tags": ["keyword", "keyword"]
}}
"""


async def analyze_commit(
    commit_sha: str,
    author_name: str,
    author_email: str,
    branch: str,
    commit_message: str,
    changed_files: list[str],
    diff_text: str,
) -> dict[str, Any]:
    if not settings.ai_configured:
        logger.warning("AI not configured — returning placeholder analysis")
        return _placeholder(commit_message, changed_files)

    if len(diff_text) > 20000:
        diff_text = diff_text[:20000] + "\n\n[diff truncated to first 20k chars]"

    prompt = PROMPT_TEMPLATE.format(
        commit_sha=commit_sha,
        author_name=author_name,
        author_email=author_email,
        branch=branch,
        commit_message=commit_message,
        changed_files=", ".join(changed_files[:15]),
        diff_text=diff_text,
    )

    try:
        if settings.AI_PROVIDER == "anthropic":
            raw = await _call_anthropic(prompt)
        else:
            raw = await _call_openai_compatible(prompt)
    except Exception as e:
        logger.exception(f"AI call failed: {e}")
        return _error()

    return _parse_response(raw)


async def _call_anthropic(prompt: str) -> str:
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=settings.AI_API_KEY)
    response = await client.messages.create(
        model=settings.AI_MODEL,
        max_tokens=4096,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text


async def _call_openai_compatible(prompt: str) -> str:
    """
    Works for: OpenAI, OpenRouter, Groq, Ollama, LMStudio, vLLM, custom.
    Auto-detects whether the endpoint supports response_format=json_object.
    """
    from openai import AsyncOpenAI

    base_url = settings.AI_BASE_URL
    api_key = settings.AI_API_KEY or "no-key"
    model = settings.AI_MODEL

    client = AsyncOpenAI(base_url=base_url, api_key=api_key)

    # JSON mode: supported by OpenAI/Groq/OpenRouter, often not by raw Ollama
    use_json_mode = settings.AI_PROVIDER in ("openai", "openrouter", "groq")

    request_kwargs = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": 4096,
        "temperature": 0.3,
    }
    if use_json_mode:
        request_kwargs["response_format"] = {"type": "json_object"}

    response = await client.chat.completions.create(**request_kwargs)
    return response.choices[0].message.content or "{}"


def _parse_response(raw: str) -> dict[str, Any]:
    raw = raw.strip()

    # Strip markdown fences if model included them despite instructions
    if raw.startswith("```"):
        lines = raw.split("\n")
        if len(lines) > 2:
            raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

    # Local models sometimes prepend reasoning. Find the first {.
    if not raw.startswith("{"):
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            raw = match.group(0)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Last-resort: try to repair common issues (trailing commas, single quotes)
        repaired = re.sub(r",\s*([}\]])", r"\1", raw)
        try:
            data = json.loads(repaired)
        except json.JSONDecodeError:
            logger.error(f"Could not parse AI response as JSON: {raw[:300]}")
            return _error()

    return _normalize(data)


def _normalize(data: dict) -> dict[str, Any]:
    defaults = {
        "summary": "",
        "change_type": "LOGIC_CHANGE",
        "is_breaking": False,
        "impact_score": 0.0,
        "affected_areas": [],
        "change_events": [],
        "api_changes": [],
        "migration_notes": None,
        "tags": [],
    }
    for k, v in defaults.items():
        if k not in data or data[k] is None and v is not None:
            data[k] = v
    try:
        data["impact_score"] = float(min(max(data.get("impact_score", 0), 0.0), 10.0))
    except (TypeError, ValueError):
        data["impact_score"] = 0.0
    data["is_breaking"] = bool(data.get("is_breaking", False))
    return data


def _placeholder(message: str, files: list[str]) -> dict[str, Any]:
    return {
        "summary": f"Commit: {message}. (AI analysis disabled — configure AI_PROVIDER + key)",
        "change_type": "LOGIC_CHANGE",
        "is_breaking": False,
        "impact_score": 1.0,
        "affected_areas": files[:5],
        "change_events": [],
        "api_changes": [],
        "migration_notes": None,
        "tags": [],
    }


def _error() -> dict[str, Any]:
    return {
        "summary": "Analysis failed — see daemon logs.",
        "change_type": "LOGIC_CHANGE",
        "is_breaking": False,
        "impact_score": 0.0,
        "affected_areas": [],
        "change_events": [],
        "api_changes": [],
        "migration_notes": None,
        "tags": [],
    }
