# gameport: working notes for Claude

User guide: README.md. Requirements: docs/SPEC.md. Design: docs/research/DESIGN.md, whose block O1-O5 at the
top overrides its body (read "bottlesmith" as "gameport"). Decisions: docs/DECISIONS.md. Evidence:
docs/research/FACTS.md. The Tier C check for the user is docs/ACCEPTANCE.md (pending until they run it).

## Verify
- `make verify` runs Tier A (`tools/verify.sh`: tools, lint, unit, stage0, skills, docs, scans, testprogs) and
  stops at the first failing group; `tools/verify.sh docs` runs one group. It needs no Wine, GPU, GPTK or game.
- `make verify-hw` runs Tier B on this Mac (test programs, `bin/gameport selftest all --negative-control --json`).
- `bin/gameport doctor` checks the installed state and names the first failing check (`--json` lists them all).
- `tools/fetch-dev-tools.sh` fetches ShellCheck, shfmt, ruff and llvm-mingw into `.tools/`, sha256-checked.
- One test module: `tools/py tools/run_unit.py test_paths`. Python always through `tools/py` (CLT python3,
  `-I -B`): `/usr/bin/python3` is a shim that may open Apple's install dialog (plat-13).

## Skills
- `/gameport <path>` (the main skill), `/gameport-troubleshoot` and `/gameport-tune` are model-invocable.
- `/gameport-setup` and `/gameport-update` are user-only (`disable-model-invocation: true`): suggest that the
  user types `/gameport-setup` when setup or doctor fails, and `/gameport-update` for a new GPTK image or runtime.

## Hand these to the user; never do them yourself
- Anything that needs sudo or the admin password: `cd '<repo>' && ./setup` in their own Terminal.
- Apple's Command Line Tools dialog; the Apple Account sign-in and the GPTK download from Apple's page.
- Gatekeeper's Open Anyway; Files & Folders and Screen Recording grants in System Settings.
- A store sign-in or two-factor code; an installer's own window; saying what is on screen (`game confirm`).
- Licences: the user accepts Apple's GPTK, Rosetta and installer licences at the tool's prompt in Terminal, or
  you pass the flag under the consent rule below.

## Rules
- Never write to, or Read, Glob or Grep, a source game folder; the CLI reads it. Never search the disk for games.
- Apple files (GPTK, D3DMetal, anything from the image) are never committed, modified, re-signed or re-hosted.
- Every process and every file change goes through `src/gameport/host.py` (`ctx.host.run`, `ctx.host.spawn`
  and its guarded writers). Unit tests use FakeHost and real temp folders, never Wine, brew, sudo or the network.
- No sudo, `xattr` or `spctl` in any spelling (the deny rules in `.claude/settings.json`), and never `./setup`.
  Its ask rules prompt the user for `./setup`, every licence flag and every destructive confirmation. The rules
  match command text only; never try to route around them.
- Licence flags (`--accept-gptk-license`, `--agree-rosetta-license`, `--accept-installer-eula`) and a destructive
  `--confirm <id>` only after the user's explicit yes in an AskUserQuestion in this session that showed the
  licence scope and the full text's path, or exactly what gets deleted or rolled back (an undo that puts a
  snapshot back takes the saved games back too). A timeout is a no; `--yes` approves plans only.
- Python 3.9.6 standard library only: `from __future__ import annotations` first, no `match`, no runtime
  `X | Y`. Stage 0 (`setup`, `bin/gameport`) is POSIX sh calling base-OS tools by absolute path.
- `data/exit-codes.json` is the single source of exit codes. After a change, paste the output of
  `bin/gameport help exit-codes --markdown` into README.md's Exit codes table and into all five
  `.claude/skills/*/references/exit-codes.md`.
- `src/gameport/layout.py` is the single source of paths under the gameport root.
- Every version, URL, flag and environment variable in code or docs needs a row in docs/research/FACTS.md; cite
  its ID (`tools/check_facts.py`). No leftover-work marker words (`tools/scan_repo.py --list-rules`).
- Commit only when the user asks; git stays local.

## Gotchas
- Call llvm-mingw by absolute path (`tools/fetch-dev-tools.sh --path llvm-mingw`): Homebrew's mingw-w64 owns
  the bare `x86_64-w64-mingw32-*` names on PATH (devtools-18).
- Every Wine call takes the `wineenv.build()` environment: `GST_REGISTRY_1_0` per engine and `XDG_CONFIG_HOME`,
  `XDG_CACHE_HOME`, `XDG_DATA_HOME`, `DXVK_STATE_CACHE_PATH`, `DXVK_LOG_PATH`, `DXMT_SHADER_CACHE_PATH` inside
  the bottle, `GST_PLUGIN_PATH` unset. Otherwise GStreamer writes `~/.cache` and DXVK the current folder
  (spike-60, spike-51).
- One `WINEMSYNC` value for every call in a bottle; stop its wineserver before changing it (perf-19).
- The CLT clang needs `-isysroot "$(xcrun --sdk macosx --show-sdk-path)"` to find CoreFoundation (judge-15).
- In zsh, `log` is a builtin: use `/usr/bin/log show` (perf-n16).
- `pgrep -f <exe>` can return Wine's loader: check every matching PID with vmmap (spike-166). The self-test's
  D3DMetal proof needs both signals, the adapter identity and D3DMetal.framework in vmmap (spike-52); a game
  launch is proven by D3DMetal.framework in vmmap, and an engine log's adapter, when present, must not name another one.
