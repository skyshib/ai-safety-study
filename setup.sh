#!/usr/bin/env bash
# ai-safety-study setup: bootstraps the data repo, configures plugin paths,
# installs LaunchAgents for the daily curator + queue watcher.
#
# Idempotent — safe to re-run. Run from a freshly-cloned repo root.
#
# Configurable via env vars (before running):
#   AI_SAFETY_STUDY_HOME — where the data repo lives (default: ~/ai-safety-study)
#   AI_SAFETY_ICLOUD_DIR — where iPad-bound PDFs go (default: iCloud Drive AI-Safety folder)
#   AI_SAFETY_SKIP_LAUNCHD — set to 1 to skip LaunchAgent install (manual cron-style use)
set -euo pipefail

DATA_REPO="${AI_SAFETY_STUDY_HOME:-$HOME/ai-safety-study}"
ICLOUD_DIR="${AI_SAFETY_ICLOUD_DIR:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/AI-Safety}"
REPO_ROOT="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
USER_NAME="${USER}"
USER_BIN="$HOME/.local/bin"
UV_BIN="$USER_BIN/uv"

echo ">>> ai-safety-study setup"
echo "  Source:   $REPO_ROOT"
echo "  Data:     $DATA_REPO"
echo "  iCloud:   $ICLOUD_DIR"
echo "  User:     $USER_NAME"
echo

# --- Tooling check ----------------------------------------------------------

if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found. Install with:"
  echo "    curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "Then re-run this script."
  exit 1
fi
UV_BIN="$(command -v uv)"

if ! command -v claude >/dev/null 2>&1; then
  echo "Warning: claude CLI not found. Install with:  npm install -g @anthropic-ai/claude-code"
  echo "Continuing — you can install the plugin manually after."
fi

# --- Place data repo at $DATA_REPO ------------------------------------------

if [ "$REPO_ROOT" = "$DATA_REPO" ]; then
  echo "Already running from $DATA_REPO — skipping copy."
else
  echo ">>> Copying framework to $DATA_REPO"
  mkdir -p "$DATA_REPO"
  # Copy plugin/ and seminal.json; do NOT clobber existing data
  cp -R "$REPO_ROOT/plugin" "$DATA_REPO/"
  [ -f "$DATA_REPO/seminal.json" ] || cp "$REPO_ROOT/seminal.json" "$DATA_REPO/"
  [ -f "$DATA_REPO/database.json" ] || cp "$REPO_ROOT/database.json" "$DATA_REPO/"
  [ -f "$DATA_REPO/queue.md" ] || cp "$REPO_ROOT/queue.md" "$DATA_REPO/"
  [ -f "$DATA_REPO/CLAUDE.md" ] || cp "$REPO_ROOT/CLAUDE.md" "$DATA_REPO/"
  [ -f "$DATA_REPO/action-items.md" ] || cp "$REPO_ROOT/action-items.md" "$DATA_REPO/"
  [ -f "$DATA_REPO/.gitignore" ] || cp "$REPO_ROOT/.gitignore" "$DATA_REPO/"
  mkdir -p "$DATA_REPO/reviews" "$DATA_REPO/papers" "$DATA_REPO/inbox/processed"
  touch "$DATA_REPO/reviews/.gitkeep" "$DATA_REPO/inbox/processed/.gitkeep"
fi

# --- Substitute __DATA_REPO__ in the installed copy --------------------------

echo ">>> Configuring paths in $DATA_REPO/plugin/"
for f in \
  "$DATA_REPO/plugin/plugins/paper-review/commands/paper-review.md" \
  "$DATA_REPO/plugin/plugins/paper-review/commands/sr-review.md" \
  "$DATA_REPO/plugin/plugins/paper-review/commands/find-papers.md" \
  "$DATA_REPO/plugin/plugins/paper-review/CLAUDE.md"; do
  if [ -f "$f" ]; then
    sed -i.bak "s|__DATA_REPO__|$DATA_REPO|g" "$f" && rm "${f}.bak"
  fi
done

# --- Initialize iCloud folder + _pending.txt --------------------------------

mkdir -p "$ICLOUD_DIR"
touch "$ICLOUD_DIR/_pending.txt"
echo ">>> iCloud Drive ready at: $ICLOUD_DIR"

# --- Init git in data repo (if not already) ---------------------------------

if [ ! -d "$DATA_REPO/.git" ]; then
  echo ">>> Initializing git in $DATA_REPO"
  ( cd "$DATA_REPO" && git init -q -b main )
  ( cd "$DATA_REPO" && git add -A && git -c commit.gpgsign=false commit -q -m "Initial setup from ai-safety-study template" )
fi

# --- Install Claude plugin --------------------------------------------------

if command -v claude >/dev/null 2>&1; then
  echo ">>> Registering plugin marketplace"
  claude plugin marketplace add "$DATA_REPO/plugin" >/dev/null 2>&1 || true
  echo ">>> Installing paper-review plugin"
  claude plugin install paper-review@ai-safety-study >/dev/null 2>&1 || true
fi

# --- Install LaunchAgents (cron + queue watcher) ----------------------------

if [ "${AI_SAFETY_SKIP_LAUNCHD:-0}" != "1" ]; then
  echo ">>> Generating LaunchAgent plists for user '$USER_NAME'"
  LA_DIR="$HOME/Library/LaunchAgents"
  mkdir -p "$LA_DIR"

  for tmpl in curator queue-watcher; do
    SRC="$DATA_REPO/plugin/plugins/paper-review/scripts/com.USER.ai-safety-${tmpl}.plist.template"
    DST="$LA_DIR/com.${USER_NAME}.ai-safety-${tmpl}.plist"
    if [ -f "$SRC" ]; then
      sed \
        -e "s|__USER__|$USER_NAME|g" \
        -e "s|__DATA_REPO__|$DATA_REPO|g" \
        -e "s|__ICLOUD_DIR__|$ICLOUD_DIR|g" \
        -e "s|__USER_BIN__|$USER_BIN|g" \
        -e "s|__UV_BIN__|$UV_BIN|g" \
        "$SRC" > "$DST"
      # Reload
      launchctl unload "$DST" 2>/dev/null || true
      launchctl load "$DST"
      echo "  Installed: com.${USER_NAME}.ai-safety-${tmpl}"
    fi
  done
fi

cat <<EOF

>>> Done.

Data repo: $DATA_REPO
iCloud:    $ICLOUD_DIR

Next steps:
  1. Restart Claude Code so the plugin commands register:
        cd "$DATA_REPO" && claude
     Available commands: /paper-review  /sr-review  /find-papers

  2. Optional: create the iPad Shortcut "AI-Safety Queue" (see CLAUDE.md
     in the data repo for the 2-min setup).

  3. Daily 7am cron will fire automatically. To test now:
        launchctl start com.${USER_NAME}.ai-safety-curator
        tail /tmp/ai-safety-curator.log

  4. To uninstall later:
        launchctl unload ~/Library/LaunchAgents/com.${USER_NAME}.ai-safety-curator.plist
        launchctl unload ~/Library/LaunchAgents/com.${USER_NAME}.ai-safety-queue-watcher.plist
        rm ~/Library/LaunchAgents/com.${USER_NAME}.ai-safety-*.plist
EOF
