---
name: gameport-setup
description: "Checks and repairs this Mac's gameport environment (the Command Line Tools, Rosetta 2, Homebrew, the pinned Wine runtime, Apple's Game Porting Toolkit libraries, the Windows test programs and the launcher binary) by running gameport doctor and working on its first failing check, and hands every step that needs an administrator password, Apple's dialog or a licence to the user's Terminal as one exact command. It shows an uninstall only as a dry-run plan unless the user explicitly asks for it and confirms. Use when the user wants to set up, check, repair or uninstall gameport, Wine, Rosetta or GPTK on this Mac, or when a gameport command failed with a setup or doctor error."
argument-hint: "[check | repair | uninstall]"
disable-model-invocation: true
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport doctor *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport setup --dry-run *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport setup --check *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport selftest *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk find *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk license *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport runtime list *)
---

# Check and repair gameport on this Mac

What the user asked: $ARGUMENTS

The CLI is "${CLAUDE_SKILL_DIR}/../../../bin/gameport" (always double-quoted), the repository's own tool; it
runs every check. Run it in exactly that spelling, `..` parts included, never by an absolute path or as
bin/gameport from the repository: this skill's permissions match only that spelling, so any other one makes
the user approve every call. The gameport folder is ${CLAUDE_SKILL_DIR}/../../..; only in commands written out
for the user's Terminal is it an absolute path without the `..` parts. Short forms such as `doctor` below mean
that CLI call with `--json --non-interactive`.

## Rules that always hold

1. **Doctor first, one failure at a time.** Run `doctor`, work only on the first failing check, then run `doctor`
   again. Never guess at a fix the result does not name.
2. **Setup runs in the user's Terminal.** Never run `./setup`, `setup` without `--dry-run` or `--check`, sudo,
   `softwareupdate`, `xcode-select --install`, `brew`, `installer`, `xattr` or `spctl`. A step that needs an
   administrator password, Apple's dialog, a prompt, a download and install, or a licence goes to the user as one
   exact command from the gameport folder, usually `cd '<gameport folder>' && ./setup`, with what they will see
   there (a password prompt once, Apple's dialog, a licence prompt).
3. **Licences belong to the user.** Rosetta's licence is accepted in Terminal, where `./setup` asks for it. Apple's
   GPTK licence follows [references/gptk-import.md](references/gptk-import.md) only: `--accept-gptk-license` is
   passed only after the user, in this session, chose "I accept" in an AskUserQuestion that showed the licence
   scope and the path of its full text. A timeout or an unclear answer is a no.
4. **Uninstall is a dry-run plan** unless the user explicitly asks to uninstall and then confirms through
   AskUserQuestion; read [references/uninstall.md](references/uninstall.md) whenever uninstalling comes up. Never
   delete a game or its bottle (its saved games are inside) unless the user explicitly asks and confirms that game
   by id. `--confirm` is passed only after that explicit yes; otherwise the user runs the command in Terminal.
5. **Every CLI call** has `--json --non-interactive` and the Bash tool's `timeout: 600000`. Branch on `code`; show
   `message` and `next_step.text`; offer `choices` through AskUserQuestion; name the `log` file when something
   failed.
6. **Ask with AskUserQuestion**, never in plain text: at most four options, and wait for the answer.
7. **Hands-on codes 10-26** are steps only the user can do: read
   [references/hands-on.md](references/hands-on.md) when a result has a code from 10 to 26.
8. **The root the CLI picks.** Never pass `--root` or set `GAMEPORT_ROOT`; another root is the user's choice,
   made in Terminal with `./setup --root DIR`. When something is not found in the CLI's root, say so and stop;
   never look in another root.

## Flow

### 1. Check

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" doctor --json --non-interactive
```

Add `--deep` when the user asked for a thorough check, or after a 90. If the CLI cannot start at all (exit 42 from
the shell wrapper, saying the Command Line Tools are not installed), nothing is set up yet: give the user
`cd '<gameport folder>' && ./setup` for Terminal, and skip to step 3.

### 2. Read the first failure

- **0**: the Mac is ready. List any warnings in plain words. To confirm that nothing is pending, run
  `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" setup --check --json --non-interactive` (0: nothing to do; 3: work
  is pending, so the user runs `./setup`). A `--no-gptk` or `--no-homebrew` the user chose once is recorded and
  holds for every later run, plain `./setup` and `setup --check` included: doctor shows it as the `gptk` warning
  "you chose --no-gptk" or the `homebrew` skip "not used (--no-homebrew)". Only when the user asks to undo it:
  `./setup --with-homebrew` brings Homebrew and winetricks back, and importing an image
  (references/gptk-import.md) brings GPTK in. A `games.<id>` warning names a game ported before GPTK was imported
  that still plays on DXVK or vkd3d; a `./setup` run that imported GPTK lists the same games in Terminal (in
  `setup --json`, as `data.provisional_games`). Give its `next_step.command`
  (`gameport game set <id> engine=default`), and say that `/gameport-update` moves such games one at a time,
  asked first, with a test launch.
- **Any failure**: name the first failing check and say in plain words what it means and its `next_step`. Read
  [references/doctor.md](references/doctor.md) to decide who fixes it and how:
  - **The user's Terminal** (most setup steps): first show what setup would do with
    `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" setup --dry-run --json --non-interactive`, then give the exact
    command and what the user will see.
  - **GPTK** (13, 14, 54, 55): references/gptk-import.md.
  - **A check this skill may run** after the user's yes: `selftest d3d12 --keep-bottle` (or the test that failed:
    `d3d11`, `media`, `all`); or, when the result names one, `gptk verify`, `gptk verify --repair`,
    `runtime verify` or `runtime verify --repair`, which are not pre-approved, so the user also approves the
    permission prompt.

### 3. Wait for the user, then check again

Ask, header "Setup", "Tell me when it has finished.": "Done, check again (Recommended)" or "Stop". After "Done",
go back to step 1. Repeat until doctor exits 0 or the user stops.

### 4. Uninstall (only when asked)

When the user's request is to uninstall, follow references/uninstall.md: show the dry-run plan, and run the real
uninstall only after the user explicitly asks and confirms.

## Reference files

- [references/doctor.md](references/doctor.md): read when doctor reports a failure, to route its fix.
- [references/hands-on.md](references/hands-on.md): read when a result has a code from 10 to 26.
- [references/gptk-import.md](references/gptk-import.md): read when GPTK is missing (13, 14) or its image is bad
  (54, 55).
- [references/uninstall.md](references/uninstall.md): read whenever uninstalling comes up.
- [references/exit-codes.md](references/exit-codes.md): read when a code is not covered above.
