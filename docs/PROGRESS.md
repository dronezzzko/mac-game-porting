# Progress snapshot (resume point)

Updated 2026-12-02. Stage: done except Tier C (docs/ACCEPTANCE.md, the user's). Branch gameport-v1; make verify green at cbffa58 (1226 tests, clean checkout: the repo root holds the user's own InstallAssistant.pkg download, which the scan flags; never touch it).

## Goal
`gameport` repo: one-command Mac setup + Claude Code skills that take a Windows game the user owns (given
by path) to a Finder launcher on Wine + Apple D3DMetal (GPTK 4). Requirements + criteria: docs/SPEC.md.

## Where things are
- Measurements: docs/research/spike-notes.md (spikes), .evidence/tierb/NN-*/ (Tier B runs, self-ignored).
- Example game baseline: .evidence/preflight/desperados3demo.{sha256,stat} (4810 files); re-checked identical
  before the first port: .evidence/tierb/05-port-by-path/source-before.{sha256,stat}.
- GPTK licence acceptance for test runs (user's yes): log each one in .evidence/gptk/license-acceptance.log.

## Tier B so far (main session, real Mac)
- 01 ./setup, no licence flag: exit 14 NEEDS_GPTK_LICENSE with exact guidance; manifest + brew diff recorded.
- 02 rerun: found the licence cache rewritten each run -> fixed (a001899); rerun now changes nothing (02b).
- 03 doctor: found 13 + "<dmg>" while the image waits in ~/Downloads -> fixed (347e40a): 14 + real path (03b).
- 04 selftest on winecx-gptk-4.8.3+none: media, d3d11, d3d12 pass (DXVK/vkd3d, adapter Apple M6), 201 s.
- 05 port --plan-only: found "no engine is installed yet" with a proven +none engine and no default ->
  fixed (81ddc7b); found the demo's UnityPlayer.dll imports only opengl32 (wined3d even with GPTK) ->
  inspect now counts graphics DLLs a binary names in its data (eabda30, D-40, build-103).
- 05 port by path on +none: OK in 40 s (APFS clone, sha256 of every file checked), id desperados-3-demo.
- 06 test launch on +none (DXVK): window "Desperados III" at 69 s, proof correctly "not D3DMetal", exit 23
  (only a person confirms the main menu); game stop: WM_CLOSE in 5 s.
- 07 launcher create (ad-hoc signed, verify intact) + open via Launch Services: launcher -> gameport -> game,
  window on screen (windows.json), Player.log "Direct3D 11.0 [level 11.0]", "Finished loading UI prefabs";
  stop closed it, launcher exited. Found: launcher runs recorded window seen=false -> fixed (eae0c4c).
  game screenshot (new, 5182857) on the running game: exit 17 without Screen Recording, nothing saved.
- Source folder after port + 2 launches: sha256 of 4810 files and stat of every entry identical to preflight.
- Removed exit 15 + the unused CrossOver gate (93636d2): nothing gameport opens meets Gatekeeper.
- 08 port by prompt (pty, Finder-drag form answered): plan, y, port, test launch, window up, exit 23; stopped.
  Found: 23's text said <id> above the real command -> fixed (c853601).
- 09 uninstall --dry-run: right plan, nothing changed; formulae lists only winetricks (the first, pre-fix setup
  run did not record cabextract/p7zip).

## Skill trials (headless claude -p, empty per-trial roots)
- Run 1 (.evidence/trials/): Skill tool itself needed approval in manual mode; triggering right for T01-T10.
- Run 2 (.evidence/trials-skill-allowed/, Skill pre-approved): right skill each time, no disk search, path
  asked for when missing (T02), 34 for a non-game (T03). T05/T06 called bin/gameport by its repo path, which
  misses the skills' allowed-tools -> all five SKILL.md now say to use only the skill-dir spelling.
- Run 3 (.evidence/trials-cli-spelling/): every gameport call used the skill-dir spelling and ran; but T05/T06
  passed --root to reach the real root -> root rule in all five skills (e9d6985).
- Run 4 (.evidence/trials-root-rule/, T05/T06): no --root, stopped at the missing game. Trials leave
  .progress/ files in the repo (the global CLAUDE.md protocol): delete .progress/ before and after each run.

## Running
- Nothing. Stage 3 review (wf_007c8a53-89a) and the final review are done and fixed.

## User answers (2026-11-19, AskUserQuestion with the licence scope and text path shown)
- GPTK licence: "Yes, accept for the import" (logged in .evidence/gptk/license-acceptance.log).
- Screen Recording: "I've granted it", but the preflight in this session still says false (Ghostty applies it
  after a relaunch, which would end the session): re-check before the main menu; else the screenshot is pending.
- Spike shader caches: deleted the six (2026-11-18 19:26-19:41); GOG Galaxy's two stay.
- Last steps: uninstall + reinstall approved; Steam approved in both modes -> silent (Valve's terms accepted).
- 10 GPTK import: first try 55 (image still attached at the spike mount; the message said "corrupt" ->
  fixed d1fe6e8); spike mount detached; retry OK in 210 s: build known 4.0b3-33039000000000-1, engine
  winecx-gptk-4.8.3+4.0b3-33039000000000-1, self-tests media/d3d11 (FL 11_1)/d3d12 (FL 12_1) with D3DMetal
  proof 2 of 2 (AMD Compatibility Mode 0x1002), made the default.
- 11 ./setup: exit 0, then a rerun changes nothing; --check 0, --dry-run "nothing to do"; doctor 0
  (30 ok, 2 warnings: both games still on +none).
- 12 make verify-hw: PASS (test programs built; selftest --negative-control; D3DMetal proven on the GPTK
  engine: d3d11 FL 11_1, d3d12 FL 12_1, AMD Compatibility Mode, 2 signals; control on +none: Apple M6).
- 13 desperados-3-demo moved to GPTK (gptk use --game), opened from its Finder launcher: vmmap of the game
  pid maps D3DMetal.framework (4) + libd3dshared (6); Player.log "Direct3D 11.0 [level 11.1]", "AMD
  Compatibility Mode (ID=0x66af)"; screenshots: title screen, then the main menu (New Game / Options / Exit
  Game) after the user pressed a key; user confirmed "Main menu is showing"; game stop WM_CLOSE 5 s;
  game confirm --main-menu yes (after the stop: a launcher run holds the shared lock -> CR-05) kept the engine
  switch, recipe status working. Found + fixed: screenshot needed any window layer and the topmost of equal
  size (3144416); ruff linted agent worktrees (24c8281). Source folder identical to preflight again.
- 14 Steam silent install (user accepted Valve's terms; .evidence/steam/eula-acceptance.log): bottle on GPTK,
  SteamSetup.exe sha256-allowlisted, /S; exit 18 with the "Sign in to Steam" window (SDL_app, 579 s);
  status 18; stop OK in 6 s.
- 15 desperados-3-demo-prompt moved to GPTK; test launch proven two-signal; its launcher (needed the naming
  fix 8532083: "Desperados 3 Demo (desperados-3-demo-prompt).app") opened: D3DMetal mapped, Player.log AMD
  Compatibility Mode; screenshot loop caught the main menu; user confirmed; stop + confirm kept the switch.
- Stage 3 fixes: all 8 code units integrated (cherry-picked eb8b1f9..worktree-wf_43617c14-dae-{1..9}; FACTS rows
  merged with .spike/tierb/keep-both.py); the checks' regressions fixed in the main session: notices restored
  without a rebuild (3016380, real engine repaired: doctor 34/34 ok), licence text control chars (1929f99), moved
  games not provisional (bfa192c), stage-0 note removed by uninstall (41fb0aa), 45 says move files out
  (02c30f6), recipe privacy for switches (87a68b3). Not fixed (reported): u4 R2, a root half-uninstalled by
  the pre-fix order (no such root exists outside this Mac's tests).
- Docs: d1-readme, d2-skills, d3-spec integrated (5d53703, c60c9ca, a205ab4, f297261); make verify 1200 tests.
- Polish integrated (56a908a, 74cb2b8; check ok). Then: HOMEBREW_NO_AUTOREMOVE for every brew call (cafb4b9,
  091b6e3), found when the real uninstall's brew uninstall winetricks also autoremoved cabextract + p7zip.
- 19 uninstall (user approved the exact list): OK in 3 s, 32 removed, 4 bottles + 3 records + README kept,
  launchers and gameport's 6 d3dm folders gone, GOG Galaxy's kept, winetricks/cabextract/p7zip gone, no pins.
  Reinstall ./setup -- --accept-gptk-license: exit 0 in 772 s (runtime + llvm-mingw downloaded again, helpers
  built, GPTK re-imported, self-tests 2/2 on GPTK, default set); a second ./setup: exit 0, no changes; manifest
  now records cabextract + p7zip as dependency_of winetricks; doctor 34/34 ok; the kept desperados-3-demo bottle
  runs on the re-imported engine through a recreated launcher (D3DMetal mapped, AMD Compatibility Mode).
- 20 final source check: 4810 files, sha256 + stat identical to the preflight baseline.
- Final review wf_496622d7-516 done: 11 confirmed, 0 refuted (.evidence/stage3/final-review-result.json).
  Fix pass wf_9721cc80-1d7 (.evidence/stage3/final-fixes-result.json), cherry-picked as 1f590d9..43d0cb9:
  COR-01 undo restores recipe requires/provisional, COR-02 one root classification + layout.json kept with
  foreign files, COR-03/SAF-01 bottle notices follow engine notices, COR-04 stage0 note test, SAF-02 ask rule
  Bash(*sh setup*), DOC-01 sticky --no-gptk/--no-homebrew + --with-homebrew, DOC-02..05 skills and SPEC.
  Its check found one gap: gptk/runtime rollback --game undid a kept engine change without the recipe ->
  fixed in the main session (cbffa58, game_cmd.rollback_engine). Docs: HOMEBREW_NO_AUTOREMOVE in README and
  DESIGN. make verify in a clean checkout of cbffa58: rc 0, 8 groups, 1226 tests.
- 21 after the fixes (real Mac, .evidence/tierb/21-after-final-fixes/): doctor 35 ok; ./setup --check 3
  because this Mac changed since 11-19 (macOS build 26C5035r -> 26C5047e, Rosetta pkg, Homebrew 7.0.15 ->
  7.0.18); ./setup re-recorded only those (2 s, rc 0); rerun rc 0, manifest byte-identical; --check 0;
  --dry-run 0 "nothing to do".
- AC6 skill runs DONE (main session, skill followed step by step, user answered each question):
  1. test program (scratchpad testgame/"Smoke Test Game": gp-d3d12-smoke.exe + GOG info "--seconds 3600"):
     inspect -> plan -> port smoke-test-game -> test launch 23 (window, D3DMetal mapped) -> user "Main menu"
     -> confirm -> launcher "Smoke Test Game.app" (opened via Launch Services: D3DMetal 4+6) -> recipe
     exported + valid -> summary. Evidence .evidence/tierb/17-skill-testprog*.
  2. example game (~/dev/Desperados 3 Demo/): inspect -> plan (found: stale +none engine line for a finished
     port -> fixed 60f79af) -> port (all steps skipped, files unchanged) -> test launch 23 two-signal ->
     user "Main menu" -> confirm -> launcher verified + opened (D3DMetal, AMD Compatibility Mode) -> recipe
     exported + valid (found: stale provisional mark -> fixed 4a578c1) -> summary. Evidence 18-skill-game.
## Known follow-ups (low)
- A kept toolchain deleted by later builds; Steam signed-in detection with the window closed; INTERNAL 1 on a
  damaged +none runtime; diagnose status after confirm; game delete with the bottle folder gone; global lock
  not taken by port; the per-game rollback's new-switch branch leaves the recipe to its keep (as game set);
  a Homebrew self-update makes ./setup --check 3 until a rerun records the new version. CrossOver 26.3 exists at ~/Applications/CrossOver.app (never touch): backend undecided.
