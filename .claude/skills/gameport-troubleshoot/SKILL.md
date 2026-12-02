---
name: gameport-troubleshoot
description: "Fixes a game already ported with gameport that will not start, crashes, shows a black screen, has no video or sound, or renders wrongly: launches it with diagnostics through the gameport CLI, matches the logs against known failure signatures, proposes exactly one reversible change, relaunches, and keeps or undoes the change by what the user then sees. Use when the user reports a problem with a game or Finder launcher set up by gameport, such as a black screen, a crash, no window, missing video or sound, wrong colours, or a launcher alert that suggested /gameport-troubleshoot."
argument-hint: "[game id] [what you see]"
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game show *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game settings *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game history *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game logs *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game launch *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game stop *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game diagnose *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game undo *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game confirm *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport selftest *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport doctor *)
---

# Troubleshoot a game set up with gameport

What the user said: $ARGUMENTS

The CLI is "${CLAUDE_SKILL_DIR}/../../../bin/gameport" (always double-quoted), the repository's own tool; it
reads every log and makes every change. Run it in exactly that spelling, `..` parts included, never by an
absolute path or as bin/gameport from the repository: this skill's permissions match only that spelling, so
any other one makes the user approve every call. The gameport folder is ${CLAUDE_SKILL_DIR}/../../..; only in
commands written out for the user's Terminal is it an absolute path without the `..` parts. Short forms such
as `game show <id>` below mean that CLI call with `--json --non-interactive`.

## Rules that always hold

1. **One reversible change at a time.** Every `game set`, `game fix` or `game deps` call needs the user's yes
   through AskUserQuestion first, and then its own permission prompt: none of them is pre-approved. Keep or undo
   each change before the next; the CLI refuses a second pending change with 94.
2. **Every CLI call** has `--json --non-interactive` and the Bash tool's `timeout: 600000`. Branch on `code`; show
   `message` and `next_step.text`; offer `choices` through AskUserQuestion; name the `log` file when something
   failed. A call cut off by the time limit, or ending with 86, 130 or 143, resumes when run again.
3. **Ask with AskUserQuestion**, never in plain text: at most four options, the recommended one first when there is
   one (never on a licence or a deletion), and wait for the answer.
4. **The CLI reads the evidence.** Never open the game's folder or its bottle with Read, Glob or Grep; use
   `game logs <id>` and `game diagnose <id>`.
5. **Never propose** anti-cheat or DRM bypasses, cracks, Microsoft media DLLs (DirectX setup, `mf`, native
   mfplat), a Steam downgrade, turning off Gatekeeper or SIP, or editing files in the user's own game folder.
6. **Never delete** a game or its bottle (its saved games are inside), and never run `./setup`, `setup`, sudo,
   `uninstall`, a `remove` verb, `xattr` or `spctl`. Licence flags and `--confirm` are passed only after the user
   chose the explicit yes in an AskUserQuestion in this session that showed what they accept or exactly what is
   deleted or rolled back (an undo that puts a snapshot back, which ends with 20 first); a timeout or an unclear
   answer is a no, and the user then runs the command in Terminal.
7. **Hands-on codes 10-26** are steps only the user can do: read
   [references/hands-on.md](references/hands-on.md) when a result has a code from 10 to 26, and give the exact
   command or System Settings place.
8. **The root the CLI picks.** Never pass `--root` or set `GAMEPORT_ROOT`: every call works in the root the
   CLI resolves by itself. When a game or a step is not found there, say so and stop; never look for it in
   another root.

## Flow

### 1. Which game

If the user's words above start with a game id, use it. Otherwise run `game list`: with one game, say which and
use it; with several, ask, header "Game", with up to four of them (the best match to the user's words first, the
rest by id through Other); with none, there is nothing to troubleshoot yet: suggest `/gameport` with the game's
folder.

### 2. Look before changing anything

Run `game show <id>` (engine, backend, copy or in place, last result, any pending change), then decide:
- **An in-place game**: first ask, header "In place": "Switch to a copy (Recommended)", "Troubleshoot in place",
  "Stop". In place, the game writes into the user's own folder and file fixes are refused (37). To switch, the
  user types `/gameport '<source path>' --id <id>-copy`, with the source path `game show` gives: the copy needs a
  new id, because this in-place game keeps its own (a port without `--id` stops with 94). This game stays until
  the user removes it.
- **A pending change without a verdict**: say what it changed, then ask "Test it now (Recommended)" (step 3, then
  keep or undo as in step 5) or "Undo it" (`game stop <id>` in case the game runs, then `game undo <id>`, as in
  step 5).
- **A problem outside this game** (a launcher alert or result naming Rosetta, GPTK or a damaged engine, such as 12,
  13, 53 or 90): run `doctor` and explain its first failing check; setup-level fixes belong to `/gameport-setup` or
  the user's Terminal.

### 3. Collect

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game launch <id> --diagnose --json --non-interactive
```

When it returns, the game may still be running; if its window covers the screen, the user can switch back with
Command-Tab. Unless the result already says the game exited early or showed no window, ask, header "Screen",
"What do you see?": "Main menu", "Black screen", "It closed or crashed", "Something else". For a problem that is
not about reaching the menu (no sound, wrong colours, controls), note the user's words for step 4. If the main
menu is up and nothing else is wrong, nothing needs changing: record it with `game confirm <id> --main-menu yes`
and go to step 6.

### 4. One change

Read [references/change-loop.md](references/change-loop.md) when you reach the first change; it covers every kind
of proposal and when to stop. In short:
1. Close the game if it still runs: `game stop <id>`.
2. `game diagnose <id>` returns `symptom`, `matched` and at most one `proposed_change`.
3. Explain the match in plain words (read [references/signatures.md](references/signatures.md) when you explain
   it) and the one change: what it changes, why it may help, and that `game undo <id>` reverts it. Ask, header
   "Change": "Apply it (Recommended)" or "Stop here".
4. After "Apply it", run exactly the proposed command: `game set <id> 'KEY=VALUE'`, `game fix <id> apply <fix>` or
   `game deps <id> add <verb>`. A dependency under a licence ends with 25 first: ask about the licence as
   [references/hands-on.md](references/hands-on.md) says under 25. A check (`selftest media`), a step for the
   user, a wait or a stop is handled as change-loop.md says.

### 5. Relaunch and decide

Launch again with exactly the step-3 command, then ask "What do you see now?": "Main menu" (or "Fixed" when the
problem was not about the menu), "Better, not there yet", "Same as before", "Worse".
- "Main menu": `game confirm <id> --main-menu yes` keeps the change and records that the menu is on screen. Done.
- "Fixed": `game confirm <id> --keep` keeps the change and leaves the recipe's main-menu verdict as it is. Done.
- "Better, not there yet": when the problem is reaching the menu, `game confirm <id> --main-menu no` keeps the
  change and records that the menu is not reached yet; for any other problem, `game confirm <id> --keep`, never
  `--main-menu no`. Back to step 4.
- "Same as before" or "Worse": `game stop <id>`, since the game may still run, then `game undo <id>` reverts it.
  Back to step 4. When the undo ends with 20, it would put a snapshot back, saved games included: ask as
  references/hands-on.md says under 20.

### 6. Stop and report

Stop when the user confirms it works, after 5 undone changes, or when `game diagnose` proposes nothing more. Then
report plainly: what was changed and kept, and what was undone (`game history <id>`); if it still fails, the
evidence folder from `game logs <id> --path` and what is left, as change-loop.md lists. When it works, remind the
user how to start it: its launcher in ~/Applications/Gameport, or in Terminal:
`'<gameport folder>/bin/gameport' game launch <id>`.

## Reference files

- [references/change-loop.md](references/change-loop.md): read when the first change comes up.
- [references/signatures.md](references/signatures.md): read when you explain what `game diagnose` matched.
- [references/hands-on.md](references/hands-on.md): read when a result has a code from 10 to 26.
- [references/exit-codes.md](references/exit-codes.md): read when a code is not covered above.
