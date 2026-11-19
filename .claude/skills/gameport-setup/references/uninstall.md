# Uninstall: the plan first, the real run only on an explicit request

Commands here are short forms: run each as the skill's CLI path with `--json --non-interactive`. None of them is
pre-approved, so the user also approves each permission prompt.

## 1. Show the plan

```
gameport uninstall --dry-run --json --non-interactive
```

Add the options the user asked for (`--keep-downloads`, `--remove-brew-formulae`, `--delete-games`) here too, the
same options the real run will use, so the plan lists exactly what it removes. It reads the install manifest,
lists what would be removed, and changes nothing (exit 0). Explain it:
- **Removed:** what gameport installed and owns: runtimes, GPTK copies, engines, test programs, caches (kept with
  `--keep-downloads`), logs and state, launchers that are unchanged, and the D3DMetal cache folders it recorded.
- **Kept:** the bottles, because they hold the games' saved games, unless the user asks to delete them; Homebrew
  formulae gameport installed, unless `--remove-brew-formulae` is given and nothing else needs them.
- **Never touched:** Homebrew itself, the Command Line Tools, Rosetta, CrossOver, Whisky bottles, Steam libraries,
  other Wine prefixes, the GPTK image, and the games' own folders.

Stop here unless the user explicitly asked to uninstall.

## 2. Confirm

Ask with AskUserQuestion, header "Uninstall", question "Uninstall gameport now? This removes: <the plan's list>.
Bottles and their saved games are kept." (when the user asked to delete games, say instead that step 4 asks which
ones). Options, none marked as recommended: "Uninstall it", "In Terminal", "Not now". Only "Uninstall it" is a
yes; a timeout, a dismissed question or other text is "Not now".

## 3. Run it

- After "Uninstall it":

  ```
  gameport uninstall --confirm uninstall --json --non-interactive
  ```

  Add `--keep-downloads` or `--remove-brew-formulae` only if the user asked for that.
- After "In Terminal": give `cd '<gameport folder>' && bin/gameport uninstall`; it shows the plan and asks the user
  to type uninstall.

## 4. Deleting games too

Only when the user explicitly asks to delete games: ask a second question, with multiple selection, that names
the bottles (up to four per question) and says that each one's saved games are deleted with it. Add
`--delete-games` and one `--confirm <game-id>` for each game the user selected there, and nothing else. Otherwise
the user runs `bin/gameport uninstall --delete-games` in Terminal and types each id there.

## 5. Results

- 0: done. `./setup` installs everything again later.
- 95: some entries remain; list them.
- 20: a confirmation was missing; the user runs the command in Terminal.
- 92: a game is still running; the user quits it, or `bin/gameport game stop <id>`.
