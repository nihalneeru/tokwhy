# codex-sim

Make genuine Codex rollout files without an OpenAI account.

`run.sh` installs the real Codex CLI from npm, points it at `fake_model.py` (a scripted
stand-in for the Responses API), and runs two short tasks in a made-up `invoicer` project.
Codex itself runs the shell commands and patches and writes the rollouts, so the files
match the real format exactly. Only the model's replies, token counts and rate-limit
readings are invented.

```sh
tools/codex-sim/run.sh /tmp/codex-sim
CODEX_HOME=/tmp/codex-sim/codex-home tokwhy explain
CODEX_HOME=/tmp/codex-sim/codex-home tokwhy limit
```

Scenarios are JSON lists of steps. Each step is one model reply:

| key | meaning |
| --- | --- |
| `kind` | `shell` (with `cmd`), `patch` (with an `apply_patch` body in `patch`), or `msg` (with `text`) |
| `miss` | `true` to report no cached tokens for this request |
| `out`, `reasoning` | output and reasoning tokens to report |
| `pct` | how much the 5-hour limit rises (default 0.6 points) |

The rollouts in `tests/fixtures/codex-0.177/` came from this script, with the Codex
system prompt removed and paths shortened. Set `CODEX_VERSION` to check a newer release.
