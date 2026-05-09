#!/usr/bin/env bash
# DevMemory installer (Linux/macOS).
# Windows users: just run `python devmemory.py` directly.
set -euo pipefail

DIR="$HOME/.devmemory"
REPO_URL="${DEVMEMORY_REPO:-https://github.com/YOU/devmemory}"

echo ""
echo "🧠 DevMemory installer"
echo ""

command -v docker >/dev/null || { echo "❌ Docker not found. Install: https://docs.docker.com/get-docker/"; exit 1; }
command -v python3 >/dev/null || { echo "❌ python3 not found. Install: https://python.org"; exit 1; }
command -v git >/dev/null || { echo "❌ git not found."; exit 1; }

if [ -d "$DIR/.git" ]; then
  echo "📦 Updating existing install at $DIR..."
  git -C "$DIR" pull --ff-only
else
  echo "📦 Cloning to $DIR..."
  git clone "$REPO_URL" "$DIR"
fi

# Install global launcher
LAUNCHER='#!/usr/bin/env bash
exec python3 "'"$DIR"'/devmemory.py" "$@"'

if [ -w "/usr/local/bin" ]; then
  echo "$LAUNCHER" | sudo tee /usr/local/bin/devmemory > /dev/null
  sudo chmod +x /usr/local/bin/devmemory
  echo "✅ Installed: /usr/local/bin/devmemory"
else
  mkdir -p "$HOME/.local/bin"
  echo "$LAUNCHER" > "$HOME/.local/bin/devmemory"
  chmod +x "$HOME/.local/bin/devmemory"
  echo "✅ Installed: $HOME/.local/bin/devmemory"
  echo "   Make sure $HOME/.local/bin is in your PATH."
fi

echo ""
echo "Next: run 'devmemory' from anywhere to start the daemon and configure your AI provider."
