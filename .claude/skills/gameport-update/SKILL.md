---
name: gameport-update
description: "Updates gameport's toolkit side by side: imports a newer Game Porting Toolkit image the user downloaded (after the user accepts Apple's licence), installs a newer pinned Wine runtime, proves with the D3D11 and D3D12 self-tests that D3DMetal renders, and switches or rolls back the default or one game at a time, removing an old version only when the user explicitly asks and confirms. Use when the user has a new GPTK download, wants a newer Wine runtime, wants to move a game to another version, or wants to go back to the previous one."
argument-hint: "[path to the GPTK .dmg | runtime | list | rollback]"
disable-model-invocation: true
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk find *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk license *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk verify *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk use *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk rollback *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport runtime list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport runtime verify *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport runtime use *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport runtime rollback *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport selftest *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game launch *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game stop *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game confirm *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport doctor *)
---

# Update GPTK or the Wine runtime, side by side

What the user asked: $ARGUMENTS

The CLI is "${CLAUDE_SKILL_DIR}/../../../bin/gameport" (always double-quoted), the repository's own tool; it
does every step. Run it in exactly that spelling, `..` parts included, never by an absolute path or as
bin/gameport from the repository: this skill's permissions match only that spelling, so any other one makes
the user approve every call. The gameport folder is ${CLAUDE_SKILL_DIR}/../../..; only in commands written out
for the user's Terminal is it an absolute path without the `..` parts. Short forms such as `gptk list` below
mean that CLI call with `--json --non-interactive`.

## Rules that always hold

1. **Side by side, one switch at a time.** A new GPTK build or runtime is added next to the current one and
   changes nothing until the user moves something. Prove it with the self-tests first, then switch either the
   default or one game, test that, and keep it or roll it back before the next switch.
2. **Apple's licence belongs to the user.** Import a GPTK image only as
   [references/gptk-import.md](references/gptk-import.md) describes: `--accept-gptk-license` is passed only after
   the user, in this session, chose "I accept" in an AskUserQuestion that showed the licence scope and the path of
   its full text. A timeout or an unclear answer is a no; then the user imports it in Terminal.
3. **Downloads and imports are asked first.** `gptk import` and `runtime install` are not pre-approved: run them
   only after the user's yes (and its permission prompt), or give the Terminal command.
4. **Removal only on an explicit request**, confirmed through AskUserQuestion with exactly what is removed, then
   `--confirm <id>`; otherwise the user runs it in Terminal. Read
   [references/switching.md](references/switching.md) whenever removal comes up. Never remove what the default or
   a game still uses. A game's rollback that would put its pre-switch snapshot back, saved games included, ends
   with 20 first and is confirmed the same way (references/switching.md).
5. **Paths come from the user.** A GPTK image path is used only as the user typed, pasted or dragged it, unchanged
   and single-quoted after `--` (each `'` written as `'\''`); otherwise `gptk find` looks in its two fixed places.
   Never search the disk, and never mount or open the image yourself.
6. **Every CLI call** has `--json --non-interactive` and the Bash tool's `timeout: 600000`. Branch on `code`; show
   `message` and `next_step.text`; offer `choices` through AskUserQuestion; name the `log` file when something
   failed. A call cut off by the time limit resumes when run again.
7. **Ask with AskUserQuestion**, never in plain text: at most four options, and wait for the answer.
8. **Never** run `./setup`, sudo, `uninstall`, `xattr` or `spctl`. Read
   [references/hands-on.md](references/hands-on.md) when a result has a code from 10 to 26.
9. **The root the CLI picks.** Never pass `--root` or set `GAMEPORT_ROOT`: every call works in the root the
   CLI resolves by itself. When a game or a step is not found there, say so and stop; never look for it in
   another root.

## Flow

Decide from the request: a path to a GPTK image, or "GPTK", is A; "runtime" is B; "list" is C; "rollback" or "go
back" is D; a removal is E. If it is unclear, ask, header "Update": "New GPTK image", "Newer Wine runtime", "Go
back", "Show versions".

### A. A newer GPTK image

1. The image: the user's path, or `gptk find`.
2. The licence and the import: follow references/gptk-import.md, adding `--no-use` to the import (in the Terminal
   command too) so the new build sits next to the current one.
3. Prove it (`gptk list` names the new engine):

   ```
   "${CLAUDE_SKILL_DIR}/../../../bin/gameport" selftest all --engine <engine-id> --require-d3dmetal --json --non-interactive
   ```

   On 84 or 85 the engine is unproven: 84 means the tests rendered without both D3DMetal proof signals, 85 that a
   test failed. Show the result's `next_step` (a run that keeps the test bottle for its logs), and move no game and
   not the default to that engine.

4. Switch one thing at a time (references/switching.md). Ask, header "Switch": "Move one game (Recommended)",
   "Make it the default", "Leave it unused". For one game, close it if it runs (`game stop <game-id>`) and run
   `gptk use <gptk-id> --game <game-id>`. A per-game switch runs no self-test: when the engine it names is not the
   one step 3 proved (the game is on another runtime), run step 3's self-test on it first, and on 84 or 85 go back
   with `gptk rollback --game <game-id>`. Then test the game:

   ```
   "${CLAUDE_SKILL_DIR}/../../../bin/gameport" game launch <game-id> --test --diagnose --json --non-interactive
   ```

   Ask, header "Screen", "What do you see?": "Main menu", "Something is wrong", "It closed or crashed". "Main menu":
   keep it with `game confirm <game-id> --main-menu yes`. Anything else, or a launch that ended with 83 or 84:
   close the game if it still runs (`game stop <game-id>`), then go back with `gptk rollback --game <game-id>`;
   a rollback that ends with 20 is asked as references/switching.md says. Then offer the next game, or the
   default (`gptk use <gptk-id>`).

### B. A newer Wine runtime

1. `runtime list`: the pinned runtimes, which are installed, and which is the default.
2. Installing one downloads its pinned archive and checks its size and sha256. Ask, header "Download": "Download
   it now", "In Terminal", "Not now". After "Download it now":
   `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" runtime install <runtime-id> --json --non-interactive`. After "In
   Terminal": `cd '<gameport folder>' && bin/gameport runtime install <runtime-id>`.
3. `runtime verify <runtime-id>`, then switch one thing at a time as in A.4, with `runtime use` and
   `runtime rollback`. As the default, `runtime use <runtime-id>` self-tests the new engine first and switches
   nothing on 85. For one game, `runtime use <runtime-id> --game <game-id>` assembles the engine and moves the
   game without a self-test, so prove the engine it names with A.3's self-test before the test launch (leave
   `--require-d3dmetal` out on a `+none` engine); on 84 or 85, `runtime rollback --game <game-id>`. That rollback
   puts the game's pre-switch snapshot back, so it ends with 20 first: ask as references/switching.md says.

### C. Show versions

`gptk list` and `runtime list`: each version, its self-test result, and the games that use it.

### D. Go back

Ask which: the default, or one game. Then `gptk rollback` or `runtime rollback`, with `--game <game-id>` for one
game, after `game stop <game-id>` in case it runs (a running game is refused with 92). 96 means there is nothing
earlier; 20, that the rollback would put the game's pre-switch snapshot back (references/switching.md). Test a
moved game with the launch in A.4.

### E. Remove an old version

Only when the user explicitly asked: follow references/switching.md.

## Reference files

- [references/gptk-import.md](references/gptk-import.md): read when you import a GPTK image, before the licence
  question.
- [references/switching.md](references/switching.md): read when a switch, a rollback or a removal comes up.
- [references/hands-on.md](references/hands-on.md): read when a result has a code from 10 to 26.
- [references/exit-codes.md](references/exit-codes.md): read when a code is not covered above.
