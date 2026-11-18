# Progress snapshot (resume point)

Updated 2026-11-18 ~19:45. Stage: 1 (research running) + spike B mostly done. Branch: main, nothing committed yet.

## Goal
`gameport` repo: one-command Mac setup + Claude Code skills that take a Windows game the user owns (given
by path) to a Finder launcher on Wine + Apple D3DMetal (GPTK 4). Requirements + criteria: docs/SPEC.md (to write).

## Where things are
- Measurements so far (host, runtime, GPTK image, smoke tests, example game, media, Steam installer):
  docs/research/spike-notes.md. Spike files: .spike/ (self-ignored, durable). Evidence: .evidence/ (self-ignored).
- Example game checksum baseline: .evidence/preflight/desperados3demo.{sha256,stat} (4810 files).
- GPTK license acceptance (authorized by user for test runs): .evidence/gptk/license-acceptance.log.
- testprogs/: d3d11_smoke.c, d3d12_smoke.c, mf_smoke.c, winlist.c, common.{c,h}; built with
  .tools/llvm-mingw-20261104 into build/testprogs/ (all compile with -Wall -Wextra -Werror).
- GPTK image mounted read-only at .spike/mnt/gptk-probe (detach when the spike is done).

## Spike verdict so far (details + evidence in spike-notes.md)
- Runtime frankea/winecx-gptk 4.8.3 (Wine 11.19 + CrossOver patches) + user's GPTK 4.0b3, assembled per
  Apple's Read Me: D3D11 and D3D12 smoke tests PASS on D3DMetal (adapter "AMD Compatibility Mode",
  D3DMetal.framework in vmmap); example game renders on D3DMetal, both boot videos play to the end,
  clean quit on WM_CLOSE. Main menu not yet visually confirmed (needs Screen Recording).
- Isolation needs: GST_REGISTRY_1_0 + XDG_CACHE_HOME under the root; replace shell-folder symlinks;
  DXVK_STATE_CACHE_PATH; strip inherited quarantine from verified GPTK copies only.

## User answers
- GPTK image: downloaded (4.0 beta 3, in ~/Downloads). License: may accept for test runs here (logged).
- Screen Recording: user will grant (still false at 19:37; re-check before screenshots).
- Admin password: ask when needed (nothing needed so far; `sudo` is denied by user settings).

## Decisions so far
- LICENSE: replace the Unlicense with MIT (user default). Progress file here (user instruction).

## Stage 1 result (done)
- Research workflow wf_bf389fee-5d6 finished (22 agents): docs/research/topics/*.md, design-drafts/, DESIGN.md.
- Reconciliation block O1-O5 added at the top of DESIGN.md: name stays gameport (no command/formula collision,
  devtools-32); licence flag only after explicit AskUserQuestion consent; port/troubleshoot/tune model-invocable,
  setup/update user-only; deny rules only sudo/xattr -d/-c/spctl; Steam reached "Sign in to Steam".
- More spikes done (spike-notes.md): isolated bottle per DESIGN 7.1-7.3 (z: removed, user-dirs.dirs redirect,
  0 invariant violations) passes D3D11/D3D12/media and runs the game; the C launcher binary (source to be renamed
  launcher/launcher.c) opened via Launch Services runs the D3D12 test on D3DMetal; D3DMetal shader cache is keyed
  by exe name.
- Decided after the docs check: AC7 stays paraphrased in SPEC (its own words trip the marker scan); a skill
  passes --confirm only after explicit AskUserQuestion consent (R-SAFE-08, same as O2). CrossOver backend:
  integration-phase item (experimental, tested with the fake host only, not runnable here: CrossOver.app absent) or a recorded deviation.
- FACTS additions owed: python `-B`/`-I` semantics (from `python3 -h` on this Mac), ubuntu-24.04 runner label.
- Cleanup owed at the end: remove the 6 d3dm cache folders my spikes created today ("Desperados III.exe",
  gp-d3d11-smoke.exe, gp-d3d12-smoke.exe, steam.exe, steamsysinfo.exe, steamwebhelper.exe in
  $(getconf DARWIN_USER_CACHE_DIR)d3dm, all created 2026-11-18 19:26-19:41); keep GalaxyClient.exe and
  "GOG Galaxy Notifications Renderer.exe" (2026-11-16, not mine). Detach .spike/mnt/gptk-probe.

## Running
- Docs workflow wf_4049bd32-ae9 (task w33eedh37): SPEC.md, DECISIONS.md, research/FACTS.md + checker.
- Foundation workflow wf_023b641c-e01 (task w0bnckugf): F0a core (bin/gameport, src/gameport/{cli,errors,host,
  state,steps,log,ui,paths}.py, data/exit-codes.json, tests/support, tests/unit) + F0b tooling (.gitignore, LICENSE
  MIT, ruff.toml, Makefile, tools/{py,verify.sh,fetch-dev-tools.sh,scan_repo.py,check_*.py}, CI) + reviewer.

## Next step
Review foundation + docs -> commit "scaffold + SPEC" -> wave A build (runtime/gptk, inspection, wineenv/bottle/
settings, stage 0 + system/brew, skills) -> wave B (port/installer/deps, game lifecycle, selftest/helpers/store,
setup_cmd/doctor/uninstall, docs) -> integrate -> Tier A green -> commit -> Tier B on hardware.
