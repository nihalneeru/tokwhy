#!/usr/bin/env bash
# Drive the real Codex CLI against the fake model and leave genuine rollouts behind.
# Needs: node/npm (for @openai/codex), python3, git. No OpenAI account or key.
#
#   tools/codex-sim/run.sh [OUT_DIR]      # default: ./codex-sim-out
#   CODEX_HOME=OUT_DIR/codex-home tokwhy list
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="$(mkdir -p "${1:-codex-sim-out}" && cd "${1:-codex-sim-out}" && pwd)"
version="${CODEX_VERSION:-0.177.4}"
port="${PORT:-8765}"

[ -x "$out/npm/node_modules/.bin/codex" ] || npm install --silent --prefix "$out/npm" "@openai/codex@$version"
codex_bin="$out/npm/node_modules/.bin/codex"

export CODEX_HOME="$out/codex-home"
mkdir -p "$CODEX_HOME"
cat > "$CODEX_HOME/config.toml" <<TOML
model = "gpt-5.5-codex"
model_provider = "fake"
approval_policy = "never"
sandbox_mode = "danger-full-access"

[model_providers.fake]
name = "fake"
base_url = "http://127.0.0.1:$port/v1"
wire_api = "responses"
env_key = "FAKE_MODEL_KEY"
request_max_retries = 0
stream_max_retries = 0
TOML

work="$out/invoicer"
if [ ! -d "$work/.git" ]; then
  python3 "$here/make_workspace.py" "$work"
  git -C "$work" init -q && git -C "$work" add -A
  git -C "$work" -c user.name=sim -c user.email=sim@example.com commit -qm init
fi

run() {  # scenario, start percent, prompt
  python3 "$here/fake_model.py" "$port" "$here/$1" --start-percent "$2" &
  local server=$!
  sleep 1
  (cd "$work" && FAKE_MODEL_KEY=unused "$codex_bin" exec --skip-git-repo-check "$3" </dev/null >/dev/null 2>&1) || true
  kill "$server"
}

run scenario-fix-rounding.json 6 "The invoice rounding tests fail. Fix totals so they round half-up like the spec says."
run scenario-readme.json 14.4 "Update the README badges"
echo "Rollouts written to $CODEX_HOME/sessions"
