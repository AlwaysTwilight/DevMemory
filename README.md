# DevMemory

> **AI engineering intelligence for your team.** Runs 100% locally — no server cost, no cloud, your code never leaves your machine.

Every git push gets a structured semantic analysis. Teammates see what changed and how it affects their code, in their IDE, the moment they `git pull`. Plus: a security scanner that **blocks pushes containing API keys**, and an interactive project graph showing who's working on what.

```
git commit  →  local daemon  →  AI analysis  →  Cursor shows context
git pull    →  local daemon  →  analyzes teammates' commits
git push    →  secret scan   →  BLOCKS if API keys detected
```

---

## Why this design

The old approach needed a public server (DigitalOcean, AWS, etc.) so GitHub could send webhooks to it. That's $5/month minimum, plus DevOps work. **This version runs entirely on each developer's machine.** Git hooks replace webhooks. SQLite + ChromaDB replace PostgreSQL + Qdrant. Zero infrastructure.

---

## Quick Start

### 1. Clone and run

```bash
git clone https://github.com/YOUR_USERNAME/devmemory
cd devmemory

# Linux/macOS
python3 devmemory.py

# Windows (PowerShell or CMD)
python devmemory.py
# or just: devmemory.bat
```

The first run launches a setup wizard:
- Choose AI provider (Anthropic / OpenAI / OpenRouter / Groq / Ollama / Custom)
- Enter API key (saved to `.env`, gitignored)
- Builds Docker image and starts the daemon

That's it. The daemon now runs in the background on `localhost:8765`.

### 2. Initialize each project

For every git repo you want to track:

```bash
cd path/to/your/project
python /path/to/devmemory/devmemory.py init
```

This installs git hooks (`post-commit`, `post-merge`, `pre-push`) and registers you as a team member.

### 3. Install the Cursor / VS Code extension

Download `devmemory-X.X.X.vsix` from the Releases page → Cursor → Extensions → `···` → Install from VSIX.

Set one setting: `devmemory.developerEmail = your@email.com`. Done.

---

## CLI Reference

```bash
# Smart default — sets up if needed, starts daemon, shows status
python devmemory.py

# Setup
python devmemory.py setup       # Re-run provider setup wizard
python devmemory.py init        # Install hooks in current repo
python devmemory.py me          # Register/update yourself in current repo

# Daemon control
python devmemory.py start       # Start daemon
python devmemory.py stop        # Stop daemon
python devmemory.py restart
python devmemory.py status      # Health + repo stats
python devmemory.py logs        # Tail logs

# Use
python devmemory.py scan        # Scan current repo for exposed secrets
python devmemory.py analyze     # Analyze HEAD commit
python devmemory.py viz         # Open project graph in browser

# Maintenance
python devmemory.py config      # Show current config (keys redacted)
python devmemory.py update      # Pull latest + rebuild
python devmemory.py doctor      # Diagnose problems
```

After running `bash install.sh` (Linux/macOS only), the global command `devmemory` is available too — same arguments.

---

## AI Provider Support

DevMemory supports any of these out of the box:

| Provider | Cost | Setup | Notes |
|----------|------|-------|-------|
| **Anthropic Claude** | Paid | Get key at console.anthropic.com | Best quality, native prompt caching |
| **OpenAI** | Paid | platform.openai.com | GPT-4o |
| **OpenRouter** | Paid | openrouter.ai | Access any model, often cheaper |
| **Groq** | Free tier | console.groq.com | Fastest inference |
| **Ollama** | **Free** | ollama.com | Local models, fully private |
| **Custom** | — | — | Any OpenAI-compatible endpoint (LMStudio, vLLM, etc.) |

### Using local models (Ollama)

```bash
# Install Ollama on your host machine
# https://ollama.com/download

# Pull a code model
ollama pull qwen2.5-coder:14b

# Configure DevMemory
python devmemory.py setup
# Choose option 5 (Ollama)
```

DevMemory will automatically use `host.docker.internal:11434` to reach Ollama from inside its container.

### Using OpenRouter (recommended for cost)

```bash
python devmemory.py setup
# Choose option 3 (OpenRouter)
# Use models like: anthropic/claude-3.5-sonnet, deepseek/deepseek-chat, qwen/qwen-2.5-coder-32b-instruct
```

### Switching providers later

Edit `.env` directly:
```env
AI_PROVIDER=ollama
AI_MODEL=qwen2.5-coder:14b
AI_BASE_URL=http://host.docker.internal:11434/v1
AI_API_KEY=ollama
```

Then: `python devmemory.py restart`

---

## Project Graph Visualization

```bash
python devmemory.py viz
```

Opens a browser window showing your project as a force-directed graph:
- **Files** (boxes) — sized by change frequency, colored by hot/cold/breaking
- **Developers** (diamonds) — linked to files they own + files they've touched
- **Commits** (circles) — sized by impact, colored by change type

Click any node for details. Filter to show only breaking changes, hide commits, etc.

Also available in Cursor: `Ctrl+Shift+P` → `DevMemory: Visualize Project Graph`.

---

## Security Scanner

The `pre-push` hook scans every commit being pushed. Blocks if it finds:

| Severity | Detected |
|----------|---------|
| CRITICAL | Anthropic / OpenAI keys, AWS keys, GCP service accounts, GitHub tokens, private keys (RSA/EC/OpenSSH/PGP), Stripe live keys |
| HIGH | Stripe test keys, SendGrid, Slack tokens, Twilio, DB connection strings with passwords, hardcoded passwords |
| MEDIUM | JWT tokens, generic `api_key=` patterns |

Block example:
```
╔══════════════════════════════════════════════════════════════╗
║  ⛔  DevMemory Security: PUSH BLOCKED                       ║
╚══════════════════════════════════════════════════════════════╝

⛔ 1 potential secret(s) found:

  [CRITICAL] Anthropic API Key
    File: src/config.py:14
    sk-a[****]****
```

The preview is always **redacted** — never shows the actual secret.

Manual scans:
```bash
python devmemory.py scan        # Full repo scan
```

Or in Cursor: `Ctrl+Shift+P` → `DevMemory: Scan for Secrets`.

---

## Team Workflow

### When you join a team using DevMemory

```bash
git clone https://github.com/team/project
cd project
python /path/to/devmemory/devmemory.py init
# Tells you who you are, registers your modules, installs hooks
```

The repo's `.devmemory/config.json` is committed and shared. Your personal `.devmemory/me.json` stays local (gitignored).

### How context spreads through the team

- Alice commits and pushes → Alice's daemon analyzes locally
- Bob runs `git pull` → Bob's daemon analyzes Alice's new commits
- Bob opens any file Alice touched → Cursor shows Alice's changes inline + summary

There's no real-time push between machines (no shared server!). The `git pull` is the sync point. This matches natural team workflow and keeps everything local.

---

## Architecture

```
┌─────────────────────────── Your Machine ───────────────────────────┐
│                                                                    │
│  git commit  ─────►  post-commit hook  ─►  POST /analyze           │
│  git pull    ─────►  post-merge hook   ─►  POST /analyze-range     │
│  git push    ─────►  pre-push hook     ─►  POST /scan/pre-push     │
│                                              │                     │
│                                              ▼                     │
│                                     ┌────────────────┐             │
│                                     │  DevMemory     │             │
│                                     │  Daemon        │             │
│                                     │  (Docker)      │             │
│                                     │  port 8765     │             │
│                                     │                │             │
│                                     │  ├ SQLite      │             │
│                                     │  └ ChromaDB    │             │
│                                     └───────┬────────┘             │
│                                             │                      │
│                                             ▼  HTTPS               │
│                                     ┌────────────────┐             │
│                                     │  AI Provider   │             │
│                                     │  (your choice) │             │
│                                     └────────────────┘             │
│                                                                    │
│   ┌────────────────┐                                               │
│   │ Cursor/VSCode  │ ─── HTTP ────► localhost:8765/context/*       │
│   │   Extension    │                                               │
│   └────────────────┘                                               │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
```

### Storage layout

Inside each git repo:
```
your-project/
└── .devmemory/
    ├── config.json     ← committed (project name, team)
    ├── me.json         ← gitignored (your personal config)
    ├── devmemory.db    ← gitignored (SQLite: commit analyses)
    └── vectors/        ← gitignored (ChromaDB embeddings)
```

The daemon itself lives wherever you cloned the repo (commonly `~/.devmemory/`).

### What gets sent over the network

| Where | What | Why |
|-------|------|-----|
| Local daemon ←→ git hooks | Commit SHAs, file paths | Trigger analysis |
| Local daemon ←→ AI provider | Diff text + change summaries | Semantic analysis |
| Local daemon ←→ Cursor | Analysis results | Display |

**Nothing else goes anywhere else.** No telemetry, no analytics, no central server.

---

## Project Structure

```
devmemory/
├── devmemory.py                # Main CLI (cross-platform)
├── devmemory                   # Bash wrapper (Linux/macOS)
├── devmemory.bat               # Batch wrapper (Windows)
├── install.sh                  # Optional global installer
├── docker-compose.yml          # Single-container deployment
├── .env.example                # Configuration template
├── .gitignore
│
├── daemon/                     # Python daemon
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py             # FastAPI app
│   │   ├── config.py           # Multi-provider config
│   │   ├── database.py         # SQLite + ChromaDB
│   │   ├── models/             # SQLAlchemy models
│   │   ├── api/
│   │   │   ├── analysis.py     # POST /analyze
│   │   │   ├── context.py      # GET /context/*
│   │   │   ├── security.py     # POST /scan/*
│   │   │   └── visualize.py    # GET /visualize
│   │   └── services/
│   │       ├── ai_service.py   # Multi-provider AI
│   │       ├── git_service.py  # Local git ops
│   │       ├── vector_service.py
│   │       ├── parser_service.py
│   │       ├── security_service.py
│   │       └── graph_service.py # Visualization graph
│   └── static/
│       └── visualize.html      # Interactive graph UI (vis-network)
│
├── hooks/                      # Git hooks
│   ├── post-commit
│   ├── post-merge
│   ├── pre-push
│   └── install.sh
│
└── cursor-extension/           # VS Code / Cursor extension
    ├── package.json
    ├── tsconfig.json
    └── src/
        ├── extension.ts
        ├── api/client.ts
        ├── panels/contextPanel.ts
        └── providers/inlineProvider.ts
```

---

## FAQ

**Does each developer need their own AI key?**
Yes — analysis runs on each person's machine using their own key. Costs are typically a few cents per active dev per day on Anthropic/OpenAI. With Ollama, it's free (just GPU/CPU).

**Can the daemon run without an AI key?**
Yes — security scanning works without one. Commit analysis returns placeholder summaries until you configure a key.

**Does my code get sent to Anthropic/OpenAI?**
Only the **diffs** of changed files (plus the commit message). Never your full codebase. With Ollama, nothing leaves your machine at all.

**What if the daemon is down when I commit?**
The hooks fail silently — git operations are never blocked. The next time the daemon is up, you can manually run `python devmemory.py analyze`.

**Can I share analyses between teammates?**
By design, no — each developer's daemon analyzes commits when they `git pull`. This avoids needing a shared server. If you really want shared state, you can commit `.devmemory/devmemory.db` (not recommended — adds churn).

**What about Windows?**
Fully supported. Use `python devmemory.py` or `devmemory.bat`. Git hooks work via Git Bash/WSL — they're shell scripts that come with git itself.

**Does the daemon auto-start on boot?**
Yes. Docker Compose's `restart: unless-stopped` policy ensures it comes back when Docker Desktop starts (which itself starts on boot).

---

## License

MIT
