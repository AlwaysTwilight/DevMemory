#!/usr/bin/env bash
# Install DevMemory git hooks into the current repo.
# Run this from inside the repo you want to protect:
#   bash /path/to/devmemory/hooks/install.sh

set -euo pipefail

REPO_ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || {
  echo "Not inside a git repository."
  exit 1
}

HOOKS_DIR="$REPO_ROOT/.git/hooks"
# Support for custom core.hooksPath
CUSTOM_HOOKS=$(git config core.hooksPath 2>/dev/null || echo "")
if [ -n "$CUSTOM_HOOKS" ]; then
  HOOKS_DIR="$REPO_ROOT/$CUSTOM_HOOKS"
  mkdir -p "$HOOKS_DIR"
fi

DEVMEMORY_HOOKS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

install_hook() {
  local hook_name="$1"
  local hook_src="$DEVMEMORY_HOOKS_DIR/$hook_name"
  local hook_dst="$HOOKS_DIR/$hook_name"

  if [ ! -f "$hook_src" ]; then
    echo "  [skip] $hook_name (source not found)"
    return
  fi

  if [ -f "$hook_dst" ] && ! grep -q "DevMemory" "$hook_dst" 2>/dev/null; then
    # Existing hook that isn't ours — chain it
    echo "  [chain] $hook_name (existing hook found, chaining)"
    cat > "$hook_dst.devmemory" < "$hook_src"
    chmod +x "$hook_dst.devmemory"
    # Append call to existing hook
    echo "" >> "$hook_dst"
    echo "# DevMemory" >> "$hook_dst"
    echo "\"$(dirname "$hook_dst")/$hook_name.devmemory\" \"\$@\"" >> "$hook_dst"
  else
    cp "$hook_src" "$hook_dst"
    chmod +x "$hook_dst"
    echo "  [ok] $hook_name"
  fi
}

echo "Installing DevMemory git hooks into: $REPO_ROOT"
echo ""
install_hook "post-commit"
install_hook "post-merge"
install_hook "pre-push"

echo ""
echo "✅ Hooks installed."
echo ""
echo "What happens now:"
echo "  git commit  → DevMemory analyzes the commit in background"
echo "  git pull    → DevMemory analyzes new teammate commits"
echo "  git push    → DevMemory scans for secrets (blocks if found)"
echo ""
echo "Make sure the DevMemory daemon is running:"
echo "  cd $(dirname "$DEVMEMORY_HOOKS_DIR")"
echo "  docker-compose up -d"
