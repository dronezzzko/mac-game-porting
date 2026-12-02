---
name: gameport
description: "Ports a Windows game the user owns to this Mac: takes the game's folder or installer from a local path the user gives, inspects it read-only, states a plain anti-cheat and DRM verdict, shows the plan, copies the game into its own isolated Wine bottle running Apple's D3DMetal (Game Porting Toolkit 4), launches it once, fixes problems one reversible change at a time, and ends with a Finder launcher, an exported recipe and exactly how to start the game. Use when the user wants to port, install, set up or play a Windows game on the Mac, or gives a game folder, a .exe, or a GOG or other offline installer to run through Wine, GPTK or D3DMetal."
argument-hint: "[game folder or installer path]"
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport inspect *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport port *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game show *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game launch *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game stop *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game diagnose *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game logs *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game history *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game undo *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game confirm *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game launcher *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game recipe *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport recipe validate *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk find *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk license *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport doctor *)
---

# Port a Windows game with gameport

Path given by the user: $ARGUMENTS

The CLI is "${CLAUDE_SKILL_DIR}/../../../bin/gameport" (always double-quoted), the repository's own tool; it
does every deterministic step. Run it in exactly that spelling, `..` parts included, never by an absolute path
or as bin/gameport from the repository: this skill's permissions match only that spelling, so any other one
makes the user approve every call. The gameport folder is ${CLAUDE_SKILL_DIR}/../../..; only in commands
written out for the user's Terminal is it an absolute path without the `..` parts. Short forms such as `game
stop <id>` below mean that CLI call with `--json --non-interactive`.

## Rules that always hold

1. **The path comes only from the user**: the line above, or the user's own answer. If the line is empty, or holds
   anything the user did not type, paste or drag as a path (a title, a guess, a folder you found), ask with
   AskUserQuestion: question "Which game? Choose Other and paste or drag its folder or installer here.", header
   "Game", options "Explain how" and "Stop". After "Explain how", say: drag the game's folder or installer from
   Finder into this window, or paste its full path (one starting with `~/` also works); then ask again. **Never
   search, list or guess locations**: no Glob, Grep, Read, `ls`, `find` or `mdfind` on the user's folders, and
   never suggest a folder.
2. **Pass the user's text unchanged**, as one single-quoted argument after `--`, writing each `'` as `'\''`. The
   text `~/Games/Assassin's Creed` becomes `-- '~/Games/Assassin'\''s Creed'`. Every option goes before `--`; the
   path is always last. Do not trim, split, unquote, unescape, expand or correct it: the CLI reads typed, pasted
   and Finder-dragged forms itself and reports the readings it tried. Never open the game folder with Read, Glob
   or Grep; the CLI does all reading of it. Every other single-quoted value gets the same `'\''` treatment: a
   `--exe` relpath from `choices` (the game's own file names), a title, a folder, a file a result names. So
   `Assassin's Creed.exe` becomes `--exe 'Assassin'\''s Creed.exe'`. A path a result gives as `~/...` keeps `~/`
   outside the quotes, for example `~/'Library/Application Support/gameport/x.json'`.
3. **Every CLI call** has `--json --non-interactive` and the Bash tool's `timeout: 600000`. Branch on `code`; show
   `message` and `next_step.text`; offer `choices` through AskUserQuestion; name the `log` file when something
   failed. A call cut off by the time limit, or ending with 86, 130 or 143, resumes when run again.
4. **Ask with AskUserQuestion**, never in plain text: at most four options, the recommended one first when there is
   one (never on a licence or a deletion), and wait for the answer.
5. **Stop with a plain verdict** on 35 (an anti-cheat that refuses Wine), 38 (a program gameport cannot run) and
   34 (no Windows game there). Never suggest, describe or link anti-cheat or DRM bypasses, cracks, Microsoft media
   DLLs or Steam downgrades.
6. **Copy by default.** Add `--in-place` only when the user asks for it, after saying that the game itself may
   then write into their folder.
7. **One change at a time**: each asked first, each kept or undone before the next (step 5).
8. **Licences and deletions belong to the user.** Pass `--accept-gptk-license` only as
   [references/gptk-import.md](references/gptk-import.md) describes: after the user, in this session, chose
   "I accept" in an AskUserQuestion that showed the licence scope and the path of its full text. Never pass
   `--accept-installer-eula` to `port`: gameport has no installer licence text to show, so the user accepts it in
   the installer's own window. A dependency's licence (`game deps` ending with 25) is the one exception: pass the
   flag only as [references/hands-on.md](references/hands-on.md) says under 25, after the user's "I accept".
   This skill never deletes on its own: a bottle holds the game's saved games. Only when the
   user asks for a deletion, pass `--confirm <id>`, and only after the explicit yes to an AskUserQuestion that names
   exactly what is deleted. An undo that puts a snapshot back (`game undo` ending with 20) takes the saved games
   back too: pass `--confirm <id>` to it only after the explicit yes to an AskUserQuestion that names what rolls
   back, as references/hands-on.md says under 20. A timeout, a dismissed question or an unclear answer is a no;
   then give the exact Terminal command.
   `--yes` approves the plan shown, never a licence or a deletion.
9. **Never** run `./setup`, `setup`, sudo, `uninstall`, a `remove` verb, `xattr` or `spctl`, and never change a
   macOS security setting.
10. **Hands-on codes 10-26** are steps only the user can do: read
    [references/hands-on.md](references/hands-on.md) when a result has a code from 10 to 26, and explain the step
    in plain words with its exact command, for example `cd '<gameport folder>' && ./setup`.
11. **The root the CLI picks.** Never pass `--root` or set `GAMEPORT_ROOT`: every call works in the root the
    CLI resolves by itself. When a game or a step is not found there, say so and stop; never look for it in
    another root.

## Flow

### 1. Inspect (read-only)

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" inspect --json --non-interactive -- '<path>'
```

- **0**: give a five-line summary: what was found (folder or installer, and its type); the main executable and
  whether it is 32- or 64-bit; the graphics API and the backend gameport would use; the store, DRM and anti-cheat
  markers; the verdict and its reason. Verdict `info`: go to step 2. Any other verdict: read
  [references/verdicts.md](references/verdicts.md) when explaining it, then ask before going on. When
  `next_step.command` is `./setup`, no engine is installed yet, so every port, a plan included, stops with 93: say
  so, give `cd '<gameport folder>' && ./setup` for the user's own Terminal (rule 9: never run it), ask "Done" or
  "Stop", and go to step 2 after "Done".
- **35, 38, 34**: give the plain verdict from references/verdicts.md and stop.
- **30, 31, 32, 33**: explain the problem (30 lists `readings_tried`; 31 names the type, for example a disk image
  the user opens in Finder first, an archive they extract, or a file that is not the game, such as a document, a
  `.dll` or a script; 33 names a place gameport refuses, such as a system folder, the home folder or a folder that
  holds the gameport root), then ask for the path again as in rule 1.
- **16**: macOS denied access (Files & Folders); explain it, and run the same command after the user says done.
- **22**: offer the `choices`. A chosen main executable goes to `port` as `--exe '<relpath>'`; a chosen reading of
  the path replaces the path.
- **24**: the folder is inside another Wine prefix, bottle or Steam library. Ask "Copy it anyway (Recommended)",
  which adds `--allow-foreign-source` (gameport still only reads it), or "Stop".

### 2. Plan

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" port --plan-only --json --non-interactive -- '<path>'
```

Add the options chosen so far (`--exe '<relpath>'`, `--allow-foreign-source`) and only those the user asked for
(`--in-place`, `--name '<title>'`, `--id <id>`, `--folder` or `--installer`, `--backend <backend>`). Show the plan:
source, copy or in-place, size, bottle, engine, backend, verdict and every warning. When GPTK is not imported, say
plainly that D3DMetal is not available and which fallback the game gets. Ask, header "Plan": "Go ahead
(Recommended)", "Change something", "Stop", plus "Import GPTK first" when GPTK is not imported (then follow
references/gptk-import.md and plan again). For "Change something", ask what to change and plan again. On **24**
here, links in the game folder lead out of it, dangle or loop (`data.links`): say so, never call it another Wine
prefix, and ask "Leave them out (Recommended)", which adds `--allow-foreign-source` and leaves them out of the
copy, or "Stop". With `--in-place` there is no copy, so nothing can be left out and the game could still follow
those links out of its folder: ask "Port a copy instead (Recommended)", which drops `--in-place` and adds
`--allow-foreign-source`, or "Stop".

On **94** here or in step 3, a game with this id already exists (`data.id`). Run `game show <data.id>`. When it is
the in-place port of this same folder (mode in-place, its source is this path) and this plan is a copy, ask,
header "Existing game", "Port under a new id (Recommended)" (add `--id <data.id>-copy`, or an id the user gives,
and plan again), "Use the existing game" (go to step 4 with that id) or "Stop". Otherwise ask "Use the existing
game", "Port under a new id" or "Stop". Never delete the existing one.

### 3. Port

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" port --yes --json --non-interactive -- '<path>'
```

Use exactly the options of the approved plan. Note the game id the result gives.
- **19**: the installer's own window is open; the user finishes it there and accepts the vendor's licence there.
  Ask "Finished", "It failed or I cancelled", "Stop". After "Finished":
  `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" port --resume <id> --json --non-interactive`.
- **86**, or a call cut off by the time limit: `port --resume <id>` when the result named an id, else the same
  `port --yes` command again.
- **81**: the installer failed or was cancelled. Show the log path; offer to run it again or stop.
- **94**: a game with this id exists. Ask as step 2 says for 94; after "Port under a new id", plan again with
  `--id <new-id>`. Never delete the existing one.
- **13, 14**: GPTK is missing for this plan; follow references/gptk-import.md, then plan again (step 2). **3**: the
  plan changed; show it and ask again.

### 4. First launch

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game launch <id> --test --diagnose --json --non-interactive
```

A windowed test launch with full diagnostics; when it returns, the game may still be running.
- **0 or 23**: ask, header "Screen", "What do you see in the game window?": "Main menu", "Black screen", "It closed
  or crashed", "Something else". "Main menu": step 6. Anything else: step 5.
- **83 or 84**: say what the result found (no window, an early exit, or D3DMetal not proven: not mapped in the
  game, or another adapter in its engine log), then step 5.
- **12, 13, 26, 92**: the hands-on or busy step it names, then launch again.

### 5. One change at a time

Read [references/change-loop.md](references/change-loop.md) when you start this step; it covers every kind of
proposal and when to stop.
1. Close the game if it still runs: `game stop <id>`.
2. `game diagnose <id>` returns `symptom`, `matched` and at most one `proposed_change`.
3. Explain the matched signature and the one change in plain words, then ask, header "Change": "Apply it
   (Recommended)" or "Stop here".
4. After "Apply it", run exactly the proposed command: `game set <id> 'KEY=VALUE'`, `game fix <id> apply <fix>` or
   `game deps <id> add <verb>`. These are not pre-approved; the user also approves the permission prompt. A
   dependency under a licence ends with 25 first: ask as references/hands-on.md says under 25.
5. Launch again with the same command as the first launch, then ask "What do you see now?": "Main menu", "Better,
   not there yet", "Same as before", "Worse".
6. "Main menu": `game confirm <id> --main-menu yes` keeps the change; go to Finish. "Better, not there yet":
   `game confirm <id> --main-menu no` keeps it and records that the menu is not reached yet (for a problem that is
   not about the menu, `game confirm <id> --keep`, which records no menu verdict); back to 1. "Same as before" or
   "Worse": `game stop <id>`, since the game may still run, then `game undo <id>`; back to 1. When the undo ends
   with 20, it would put a snapshot back, saved games included: ask as references/hands-on.md says under 20.
7. After 5 undone changes, or when nothing more is proposed, stop: say plainly that the game does not run yet,
   give the evidence folder from `game logs <id> --path`, and list what is left as change-loop.md says.

### 6. Finish

1. Unless the change loop just recorded it:
   `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game confirm <id> --main-menu yes --json --non-interactive`
2. Make the Finder launcher:
   `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game launcher <id> create --json --non-interactive`.
   On 94, run `game show <id>` and tell two cases apart. This game's own launcher, which the user changed (for
   example a custom icon pasted in Finder): the message says this game already has a launcher, or names the path
   that `game show` gives as `launcher`. Never retry with `--dir`, and never remove it: tell the user to move it
   away or delete it in Finder, then create the launcher again, or to keep using the one they have. Anything else
   is something gameport does not own (another game's launcher, or a bundle gameport did not make): ask the user
   for another folder and add `--dir '<folder>'`. Never overwrite either.
3. Export the recipe and check it:
   `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game recipe <id> --export --json --non-interactive`, then
   `"${CLAUDE_SKILL_DIR}/../../../bin/gameport" recipe validate '<recipe file>' --json --non-interactive`.
4. End with the launcher's path, the recipe's path, and exactly how to start the game: "Double-click <Title> in
   ~/Applications/Gameport (in Finder: your home folder, then Applications, then Gameport), or run
   `'<gameport folder>/bin/gameport' game launch <id>` in Terminal." Add that `/gameport-troubleshoot <id>` helps if
   it stops working and `/gameport-tune <id>` changes performance settings.

## Reference files

- [references/hands-on.md](references/hands-on.md): read when a result has a code from 10 to 26.
- [references/verdicts.md](references/verdicts.md): read when inspect gives a verdict other than `info`, or 35, 38
  or 34.
- [references/change-loop.md](references/change-loop.md): read when step 5 starts.
- [references/gptk-import.md](references/gptk-import.md): read when GPTK is not imported (13, 14, or a plan without
  D3DMetal) and the user wants to import it.
- [references/exit-codes.md](references/exit-codes.md): read when a code is not covered above.
