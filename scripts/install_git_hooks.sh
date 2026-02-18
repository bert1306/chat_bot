#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOOKS_DIR="$ROOT_DIR/.git/hooks"

if [ ! -d "$HOOKS_DIR" ]; then
  echo "No .git/hooks found. Is this a git repo?"
  exit 1
fi

cat > "$HOOKS_DIR/post-merge" <<'HOOK'
#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
source "$ROOT_DIR/.venv/bin/activate" || true
PYTHONPATH="$ROOT_DIR" pytest -q "$ROOT_DIR/tests" || exit 1
HOOK

cat > "$HOOKS_DIR/post-checkout" <<'HOOK'
#!/usr/bin/env bash
set -euo pipefail
# Only run on branch switch (not file checkout)
if [ "$3" != "1" ]; then
  exit 0
fi
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
source "$ROOT_DIR/.venv/bin/activate" || true
PYTHONPATH="$ROOT_DIR" pytest -q "$ROOT_DIR/tests" || exit 1
HOOK

chmod +x "$HOOKS_DIR/post-merge" "$HOOKS_DIR/post-checkout"

echo "Installed git hooks: post-merge, post-checkout"
