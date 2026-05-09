#!/usr/bin/env python3
"""
DevMemory CLI — single command for everything.

Usage after cloning the repo:
  python devmemory.py            # smart default: setup if needed, start daemon, show status
  python devmemory.py init       # initialize current git repo (install hooks)
  python devmemory.py start      # start the daemon
  python devmemory.py stop       # stop the daemon
  python devmemory.py status     # daemon health + repo stats
  python devmemory.py viz        # open graph visualization in browser
  python devmemory.py scan       # scan current repo for secrets
  python devmemory.py logs       # tail daemon logs
  python devmemory.py config     # show/edit AI provider config
  python devmemory.py me         # register yourself in current repo
  python devmemory.py update     # rebuild and restart daemon
  python devmemory.py doctor     # diagnose problems

After first install, also available as global `devmemory` command.
"""
from __future__ import annotations
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

DAEMON_URL = "http://127.0.0.1:8765"
SCRIPT_DIR = Path(__file__).resolve().parent
ENV_FILE = SCRIPT_DIR / ".env"

# ── Terminal colors ─────────────────────────────────────────────────────────

class C:
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    RESET = "\033[0m"

if platform.system() == "Windows":
    # Enable ANSI on Windows 10+
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
    except Exception:
        for attr in dir(C):
            if not attr.startswith("_"):
                setattr(C, attr, "")


def info(msg: str) -> None:    print(f"{C.CYAN}ℹ{C.RESET}  {msg}")
def success(msg: str) -> None: print(f"{C.GREEN}✓{C.RESET}  {msg}")
def warn(msg: str) -> None:    print(f"{C.YELLOW}⚠{C.RESET}  {msg}")
def fail(msg: str) -> None:    print(f"{C.RED}✗{C.RESET}  {msg}")
def header(msg: str) -> None:  print(f"\n{C.BOLD}{C.MAGENTA}━━ {msg} ━━{C.RESET}")


# ── HTTP helpers ────────────────────────────────────────────────────────────

def http_get(path: str, timeout: int = 5) -> dict | None:
    try:
        with urlopen(f"{DAEMON_URL}{path}", timeout=timeout) as resp:
            return json.loads(resp.read())
    except (URLError, HTTPError, json.JSONDecodeError, TimeoutError):
        return None


def http_post(path: str, body: dict, timeout: int = 30) -> dict | None:
    try:
        req = Request(
            f"{DAEMON_URL}{path}",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except (URLError, HTTPError, json.JSONDecodeError, TimeoutError) as e:
        warn(f"Daemon request failed: {e}")
        return None


# ── System checks ───────────────────────────────────────────────────────────

def have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def docker_running() -> bool:
    if not have("docker"):
        return False
    try:
        subprocess.run(
            ["docker", "info"],
            capture_output=True,
            timeout=5,
            check=True,
        )
        return True
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False


def daemon_running() -> bool:
    health = http_get("/health", timeout=2)
    return health is not None and health.get("status") == "ok"


def in_git_repo() -> tuple[bool, str | None]:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            return True, result.stdout.strip()
    except Exception:
        pass
    return False, None


# ── .env management ─────────────────────────────────────────────────────────

def load_env() -> dict[str, str]:
    if not ENV_FILE.exists():
        return {}
    env: dict[str, str] = {}
    for line in ENV_FILE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def save_env(env: dict[str, str]) -> None:
    lines = ["# DevMemory environment configuration", "# This file is gitignored — do NOT commit", ""]
    for key in sorted(env):
        lines.append(f"{key}={env[key]}")
    ENV_FILE.write_text("\n".join(lines) + "\n")
    if hasattr(os, "chmod"):
        try:
            os.chmod(ENV_FILE, 0o600)  # restrict to owner
        except Exception:
            pass


# ── Setup wizard ────────────────────────────────────────────────────────────

PROVIDERS = {
    "1": ("anthropic", "Anthropic Claude (best quality, paid)", "claude-sonnet-4-6"),
    "2": ("openai", "OpenAI GPT-4 (paid)", "gpt-4o"),
    "3": ("openrouter", "OpenRouter (any model, paid, often cheaper)", "anthropic/claude-3.5-sonnet"),
    "4": ("groq", "Groq (fast inference, paid)", "llama-3.3-70b-versatile"),
    "5": ("ollama", "Ollama local model (FREE, runs on your machine)", "qwen2.5-coder:14b"),
    "6": ("custom", "Custom OpenAI-compatible endpoint (LMStudio, vLLM, etc.)", ""),
}


def first_run_setup() -> dict[str, str]:
    header("DevMemory First-Time Setup")

    print("Choose your AI provider:\n")
    for k, (name, desc, _) in PROVIDERS.items():
        print(f"  {C.BOLD}{k}{C.RESET}) {name:<12} — {desc}")
    print()

    choice = input(f"Provider [{C.BOLD}1-6{C.RESET}, default 1]: ").strip() or "1"
    if choice not in PROVIDERS:
        choice = "1"
    provider, _, default_model = PROVIDERS[choice]

    env = {"AI_PROVIDER": provider}

    if provider == "ollama":
        print()
        info("Ollama runs models locally — no API key needed.")
        info("Make sure Ollama is running: https://ollama.com/download")
        info("Pull a coding model first: ollama pull qwen2.5-coder:14b")
        print()
        model = input(f"Model name [{C.DIM}{default_model}{C.RESET}]: ").strip() or default_model
        env["AI_MODEL"] = model
        # On Linux Docker host networking; on Mac/Windows host.docker.internal
        env["AI_BASE_URL"] = "http://host.docker.internal:11434/v1"
        env["AI_API_KEY"] = "ollama"

    elif provider == "custom":
        print()
        url = input("OpenAI-compatible base URL (e.g. http://localhost:1234/v1): ").strip()
        model = input("Model name: ").strip()
        key = input("API key (press Enter if none): ").strip() or "no-key"
        env["AI_BASE_URL"] = url
        env["AI_MODEL"] = model
        env["AI_API_KEY"] = key

    else:
        print()
        urls = {
            "anthropic": "https://console.anthropic.com",
            "openai": "https://platform.openai.com/api-keys",
            "openrouter": "https://openrouter.ai/keys",
            "groq": "https://console.groq.com/keys",
        }
        info(f"Get an API key from: {C.BLUE}{urls.get(provider, '')}{C.RESET}")
        key = input(f"API key for {provider}: ").strip()

        key_env = {
            "anthropic": "ANTHROPIC_API_KEY",
            "openai": "OPENAI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "groq": "GROQ_API_KEY",
        }[provider]
        env[key_env] = key

        model = input(f"Model [{C.DIM}{default_model}{C.RESET}]: ").strip() or default_model
        env["AI_MODEL"] = model

    save_env(env)
    success(f"Saved configuration to {ENV_FILE}")
    return env


# ── Docker operations ───────────────────────────────────────────────────────

def docker_compose(*args: str, capture: bool = False) -> subprocess.CompletedProcess:
    # Try `docker compose` (v2) first, fall back to `docker-compose`
    base = ["docker", "compose"] if have("docker") else None
    if base is None:
        raise RuntimeError("Docker not found")

    try:
        result = subprocess.run(
            base + list(args),
            cwd=SCRIPT_DIR,
            capture_output=capture,
            text=True,
            check=True,
        )
        return result
    except subprocess.CalledProcessError:
        # Fall back to v1
        return subprocess.run(
            ["docker-compose"] + list(args),
            cwd=SCRIPT_DIR,
            capture_output=capture,
            text=True,
            check=True,
        )


def start_daemon() -> bool:
    info("Starting DevMemory daemon...")
    try:
        docker_compose("up", "-d", "--build")
    except subprocess.CalledProcessError as e:
        fail(f"Failed to start daemon: {e}")
        return False

    info("Waiting for daemon to be ready (first run takes ~2 min for embedding model)...")
    for _ in range(60):
        if daemon_running():
            success("Daemon is healthy")
            return True
        time.sleep(2)
    warn("Daemon did not become healthy in 2 minutes")
    info("Check logs: python devmemory.py logs")
    return False


def stop_daemon() -> None:
    info("Stopping daemon...")
    try:
        docker_compose("down")
        success("Daemon stopped")
    except subprocess.CalledProcessError as e:
        fail(f"Failed to stop daemon: {e}")


# ── Commands ────────────────────────────────────────────────────────────────

def cmd_default() -> int:
    """Smart default: setup if needed, ensure daemon running, show status."""
    header("DevMemory")

    if not docker_running():
        fail("Docker is not running. Install Docker Desktop and start it: https://docker.com/get-started")
        return 1

    env = load_env()
    if not env:
        env = first_run_setup()

    if not daemon_running():
        if not start_daemon():
            return 1

    return cmd_status()


def cmd_init() -> int:
    """Initialize DevMemory in the current git repo."""
    ok, repo = in_git_repo()
    if not ok or not repo:
        fail("Not inside a git repository. Run `git init` first.")
        return 1

    header(f"Initializing DevMemory in {Path(repo).name}")

    # Install git hooks
    hooks_src = SCRIPT_DIR / "hooks"
    hooks_dst = Path(repo) / ".git" / "hooks"
    custom = subprocess.run(
        ["git", "-C", repo, "config", "core.hooksPath"],
        capture_output=True, text=True,
    ).stdout.strip()
    if custom:
        hooks_dst = Path(repo) / custom
        hooks_dst.mkdir(parents=True, exist_ok=True)

    for hook_name in ("post-commit", "post-merge", "pre-push"):
        src = hooks_src / hook_name
        dst = hooks_dst / hook_name
        if src.exists():
            shutil.copy2(src, dst)
            try:
                os.chmod(dst, 0o755)
            except Exception:
                pass
            success(f"Installed {hook_name}")

    # Create .devmemory/ scaffold
    dm_dir = Path(repo) / ".devmemory"
    dm_dir.mkdir(exist_ok=True)
    config_file = dm_dir / "config.json"
    if not config_file.exists():
        config_file.write_text(json.dumps({
            "project_name": Path(repo).name,
            "ai_provider": load_env().get("AI_PROVIDER", "anthropic"),
            "team": [],
        }, indent=2))
        success("Created .devmemory/config.json (commit this — shared project settings)")

    # Update .gitignore
    gi = Path(repo) / ".gitignore"
    gi_lines = gi.read_text().splitlines() if gi.exists() else []
    additions = [
        "",
        "# DevMemory — local data (do not commit)",
        ".devmemory/devmemory.db",
        ".devmemory/devmemory.db-journal",
        ".devmemory/vectors/",
        ".devmemory/me.json",
        ".devmemory/logs/",
    ]
    if not any("devmemory.db" in line for line in gi_lines):
        gi_lines.extend(additions)
        gi.write_text("\n".join(gi_lines) + "\n")
        success("Updated .gitignore")

    # Personal config
    me_file = dm_dir / "me.json"
    if not me_file.exists():
        cmd_me(repo)

    print()
    success(f"DevMemory initialized in {Path(repo).name}")
    info("From now on:")
    print(f"  • {C.GREEN}git commit{C.RESET}  → analyzed in background")
    print(f"  • {C.GREEN}git pull{C.RESET}    → teammate commits analyzed")
    print(f"  • {C.GREEN}git push{C.RESET}    → secret scan blocks if found")
    return 0


def cmd_me(repo_override: str | None = None) -> int:
    """Register yourself in the current repo."""
    if repo_override:
        repo = repo_override
    else:
        ok, repo = in_git_repo()
        if not ok or not repo:
            fail("Not inside a git repository.")
            return 1

    me_file = Path(repo) / ".devmemory" / "me.json"
    me_file.parent.mkdir(parents=True, exist_ok=True)

    existing: dict = {}
    if me_file.exists():
        existing = json.loads(me_file.read_text())

    print()
    info("Tell DevMemory who you are (this is local only — gitignored)")
    name = input(f"Your name [{C.DIM}{existing.get('name', '')}{C.RESET}]: ").strip() or existing.get("name", "")
    email = input(f"Your email [{C.DIM}{existing.get('email', '')}{C.RESET}]: ").strip() or existing.get("email", "")
    mods_default = ", ".join(existing.get("modules", []))
    mods_in = input(f"Modules you own (comma-separated) [{C.DIM}{mods_default}{C.RESET}]: ").strip() or mods_default
    modules = [m.strip() for m in mods_in.split(",") if m.strip()]

    me_file.write_text(json.dumps({
        "name": name, "email": email, "modules": modules,
    }, indent=2))
    success(f"Saved {me_file}")
    return 0


def cmd_start() -> int:
    if not docker_running():
        fail("Docker is not running.")
        return 1
    return 0 if start_daemon() else 1


def cmd_stop() -> int:
    stop_daemon()
    return 0


def cmd_restart() -> int:
    stop_daemon()
    return cmd_start()


def cmd_status() -> int:
    header("Status")
    if not daemon_running():
        warn("Daemon is not running")
        info("Start with: python devmemory.py start")
        return 1

    health = http_get("/health") or {}
    success(f"Daemon is running on {DAEMON_URL}")
    print(f"  Provider:    {C.BOLD}{health.get('ai_provider', 'unknown')}{C.RESET}")
    print(f"  Model:       {health.get('ai_model', 'unknown')}")
    print(f"  AI configured: {'yes' if health.get('ai_configured') else f'{C.RED}no{C.RESET}'}")

    ok, repo = in_git_repo()
    if ok and repo:
        print()
        params = urlencode({"repo_path": repo})
        stats = http_get(f"/context/status?{params}")
        if stats:
            print(f"  Repo:        {C.BOLD}{Path(repo).name}{C.RESET}")
            print(f"  Analyzed:    {stats.get('total_analyzed', 0)} commits")
            print(f"  Breaking:    {stats.get('breaking_changes', 0)}")
    return 0


def cmd_logs() -> int:
    try:
        docker_compose("logs", "-f", "--tail", "100")
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as e:
        fail(f"Could not fetch logs: {e}")
        return 1
    return 0


def cmd_scan() -> int:
    ok, repo = in_git_repo()
    if not ok or not repo:
        fail("Not inside a git repository.")
        return 1
    if not daemon_running():
        fail("Daemon is not running. Start with: python devmemory.py start")
        return 1

    info(f"Scanning {Path(repo).name} for secrets...")
    result = http_post("/scan/repo", {"repo_path": repo})
    if not result:
        return 1

    print()
    print(result.get("report", ""))
    return 0 if result.get("safe") else 2


def cmd_analyze() -> int:
    ok, repo = in_git_repo()
    if not ok or not repo:
        fail("Not inside a git repository.")
        return 1
    if not daemon_running():
        fail("Daemon is not running.")
        return 1

    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True, text=True, cwd=repo,
    ).stdout.strip()
    if not sha:
        fail("No HEAD commit found.")
        return 1

    info(f"Queueing analysis of {sha[:8]}...")
    result = http_post("/analyze", {"sha": sha, "repo_path": repo})
    success("Queued. Run `python devmemory.py status` in a moment.")
    return 0 if result else 1


def cmd_viz() -> int:
    ok, repo = in_git_repo()
    if not ok or not repo:
        fail("Not inside a git repository.")
        return 1
    if not daemon_running():
        fail("Daemon is not running.")
        return 1

    params = urlencode({"repo_path": repo})
    url = f"{DAEMON_URL}/visualize?{params}"
    info(f"Opening {url}")
    webbrowser.open(url)
    return 0


def cmd_config() -> int:
    env = load_env()
    if not env:
        info("No config yet — running first-time setup.")
        first_run_setup()
        return cmd_restart()

    header("Current Configuration")
    for k, v in sorted(env.items()):
        # Redact API keys in display
        if "KEY" in k and v:
            v = v[:6] + "*" * 12 + v[-4:] if len(v) > 12 else "****"
        print(f"  {C.BOLD}{k}{C.RESET} = {v}")
    print()
    print(f"Edit {ENV_FILE} or run `python devmemory.py setup` to reconfigure.")
    return 0


def cmd_setup() -> int:
    """Re-run the setup wizard."""
    first_run_setup()
    return cmd_restart()


def cmd_update() -> int:
    info("Pulling latest...")
    if (SCRIPT_DIR / ".git").exists():
        try:
            subprocess.run(["git", "pull", "--ff-only"], cwd=SCRIPT_DIR, check=True)
        except subprocess.CalledProcessError:
            warn("git pull failed — manual update needed")
    info("Rebuilding Docker image...")
    try:
        docker_compose("build")
        docker_compose("up", "-d")
        success("Updated")
    except subprocess.CalledProcessError as e:
        fail(f"Update failed: {e}")
        return 1
    return 0


def cmd_doctor() -> int:
    """Diagnose problems."""
    header("Diagnostic")

    if have("docker"):
        success("docker is installed")
    else:
        fail("docker is NOT installed — install Docker Desktop")

    if docker_running():
        success("docker daemon is running")
    else:
        fail("docker daemon is NOT running")

    if have("git"):
        success("git is installed")
    else:
        fail("git is NOT installed")

    env = load_env()
    if env:
        success(f".env file exists at {ENV_FILE}")
        provider = env.get("AI_PROVIDER", "?")
        success(f"AI provider: {provider}")
    else:
        warn(".env file does not exist — run setup")

    if daemon_running():
        success(f"daemon is running at {DAEMON_URL}")
        health = http_get("/health") or {}
        if health.get("ai_configured"):
            success("AI is configured")
        else:
            warn("AI is NOT configured (no API key in environment)")
    else:
        warn("daemon is NOT running")

    ok, repo = in_git_repo()
    if ok:
        success(f"in git repo: {repo}")
        hooks_dir = Path(repo) / ".git" / "hooks"
        for hook in ("post-commit", "post-merge", "pre-push"):
            if (hooks_dir / hook).exists():
                success(f"hook installed: {hook}")
            else:
                warn(f"hook NOT installed: {hook} — run `python devmemory.py init`")
    else:
        info("not in a git repo")

    return 0


# ── Entry point ─────────────────────────────────────────────────────────────

COMMANDS = {
    "init": cmd_init,
    "me": cmd_me,
    "start": cmd_start,
    "stop": cmd_stop,
    "restart": cmd_restart,
    "status": cmd_status,
    "logs": cmd_logs,
    "scan": cmd_scan,
    "analyze": cmd_analyze,
    "viz": cmd_viz,
    "visualize": cmd_viz,
    "config": cmd_config,
    "setup": cmd_setup,
    "update": cmd_update,
    "doctor": cmd_doctor,
}


def usage() -> None:
    print(f"""{C.BOLD}DevMemory CLI{C.RESET}  — AI engineering intelligence (local-first)

{C.BOLD}Usage:{C.RESET} python devmemory.py [command]

{C.BOLD}Setup:{C.RESET}
  setup            Run setup wizard (choose AI provider)
  init             Initialize DevMemory in current git repo
  me               Register yourself in current repo

{C.BOLD}Operations:{C.RESET}
  start            Start the daemon
  stop             Stop the daemon
  restart          Restart the daemon
  status           Show daemon + repo status
  logs             Tail daemon logs

{C.BOLD}Use:{C.RESET}
  scan             Scan current repo for exposed secrets
  analyze          Analyze HEAD commit
  viz              Open project graph visualization in browser

{C.BOLD}Maintenance:{C.RESET}
  config           Show current configuration
  update           Pull latest + rebuild
  doctor           Diagnose problems

Run with no argument for smart default (auto-setup + start + status).
""")


def main() -> int:
    if len(sys.argv) < 2:
        return cmd_default()

    cmd = sys.argv[1]
    if cmd in ("-h", "--help", "help"):
        usage()
        return 0

    fn = COMMANDS.get(cmd)
    if not fn:
        fail(f"Unknown command: {cmd}")
        usage()
        return 1
    return fn()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        sys.exit(130)
