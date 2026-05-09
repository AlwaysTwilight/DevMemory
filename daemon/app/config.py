"""
Daemon configuration.

API keys are read from environment ONLY (never from files in the repo).
Project settings come from .devmemory/config.json (committable).
Personal settings come from .devmemory/me.json (gitignored).
"""
import json
import os
from pathlib import Path
from typing import Optional


class Settings:
    # ── Daemon ────────────────────────────────────────────────────────
    HOST: str = "0.0.0.0"   # inside Docker; bound to 127.0.0.1 on host
    PORT: int = 8765

    # ── AI Provider ───────────────────────────────────────────────────
    # Supported: anthropic | openai | openrouter | groq | ollama | custom
    @property
    def AI_PROVIDER(self) -> str:
        return os.environ.get("AI_PROVIDER", "anthropic").lower()

    @property
    def AI_MODEL(self) -> str:
        if env_model := os.environ.get("AI_MODEL"):
            return env_model
        defaults = {
            "anthropic": "claude-sonnet-4-6",
            "openai": "gpt-4o",
            "openrouter": "anthropic/claude-3.5-sonnet",
            "groq": "llama-3.3-70b-versatile",
            "ollama": "qwen2.5-coder:14b",
            "custom": "",
        }
        return defaults.get(self.AI_PROVIDER, "")

    @property
    def AI_BASE_URL(self) -> Optional[str]:
        if explicit := os.environ.get("AI_BASE_URL"):
            return explicit
        defaults = {
            "openai": "https://api.openai.com/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "groq": "https://api.groq.com/openai/v1",
            "ollama": "http://host.docker.internal:11434/v1",
        }
        return defaults.get(self.AI_PROVIDER)

    @property
    def AI_API_KEY(self) -> Optional[str]:
        # Provider-specific keys take precedence; AI_API_KEY is the generic fallback
        provider_key_env = {
            "anthropic": "ANTHROPIC_API_KEY",
            "openai": "OPENAI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "groq": "GROQ_API_KEY",
        }.get(self.AI_PROVIDER)

        if provider_key_env:
            if v := os.environ.get(provider_key_env):
                return v
        if v := os.environ.get("AI_API_KEY"):
            return v
        # Ollama doesn't need a real key
        if self.AI_PROVIDER == "ollama":
            return "ollama"
        return None

    @property
    def ai_configured(self) -> bool:
        return bool(self.AI_API_KEY) and bool(self.AI_MODEL)

    # ── Storage ───────────────────────────────────────────────────────
    def get_data_dir(self, repo_path: str) -> Path:
        d = Path(repo_path) / ".devmemory"
        d.mkdir(exist_ok=True)
        return d

    def get_db_path(self, repo_path: str) -> str:
        return str(self.get_data_dir(repo_path) / "devmemory.db")

    def get_vector_dir(self, repo_path: str) -> str:
        d = self.get_data_dir(repo_path) / "vectors"
        d.mkdir(exist_ok=True)
        return str(d)

    def get_project_config(self, repo_path: str) -> dict:
        """Reads .devmemory/config.json — committable, no secrets."""
        config_file = self.get_data_dir(repo_path) / "config.json"
        if config_file.exists():
            try:
                return json.loads(config_file.read_text())
            except Exception:
                pass
        return {}

    def get_developer_config(self, repo_path: str) -> Optional[dict]:
        """Reads .devmemory/me.json — gitignored personal config."""
        me_file = self.get_data_dir(repo_path) / "me.json"
        if me_file.exists():
            try:
                return json.loads(me_file.read_text())
            except Exception:
                pass
        return None

    # ── Security ──────────────────────────────────────────────────────
    BLOCK_PUSH_ON_SECRETS: bool = True
    SECRET_SCAN_SEVERITY_THRESHOLD: str = "HIGH"


settings = Settings()
