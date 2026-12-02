# The one-change loop

The gameport and gameport-troubleshoot skills fix a game that does not reach its main menu by changing one thing
at a time, and keeping or undoing each change by what the user then sees. Commands below are short forms: run
each as the skill's CLI path with `--json --non-interactive`, as SKILL.md says.

## Why one at a time

The CLI enforces it: `game set` takes exactly one `KEY=VALUE` (a second pair is a usage error, 2), and a new
change is refused with 94 while the last one has no keep-or-undo verdict. Every change goes into the game's
ledger with what it was before and how to undo it, and into the recipe's history once kept.

## 1. Collect

The launch with diagnostics (`--diagnose`) records Wine's DLL loading, the media pipeline, the window list, the
loaded libraries and the D3DMetal system log. Then:

```
gameport game diagnose <id> --json --non-interactive
```

It sorts the evidence into signals that look good (window seen, D3DMetal loaded, no failure signature) and
matched failure signatures, and returns `symptom`, `matched` and at most one `proposed_change`. Close a game
that is still running with `gameport game stop <id>` before a change, an undo or the next launch: each is refused
with 92 while the bottle runs, also when the game was started from its Finder launcher.

## 2. Explain and ask

Say in plain words what was seen ("the window opened, but no video decoder started"), the one change, why it may
help, and that `gameport game undo <id>` reverts it. Ask with AskUserQuestion, header "Change": "Apply it
(Recommended)" or "Stop here". Never apply a change the user did not say yes to in this session.

## 3. Apply

| The proposal | What to do |
|---|---|
| a setting: `game set <id> 'KEY=VALUE'` | Run exactly that. Add `--experimental` only if the result marks the setting experimental and the user said yes after hearing that. |
| a file fix: `game fix <id> apply <fix>` | Run it. It moves files aside inside the bottle's copy, with hashes, and `game fix <id> revert <fix>` restores them. On a game run in place it is refused (37): offer to port the game again as a copy. |
| a dependency: `game deps <id> add <verb>` | Run it. gameport snapshots the bottle first, and undo restores the snapshot, so an undo also takes back the saved games made since and asks first (20, see [hands-on.md](hands-on.md)). Only the allowlisted verbs exist. A dependency under a licence (corefonts, vcrun2022, d3dcompiler_47) first ends with 25 and installs nothing: ask about its licence as [hands-on.md](hands-on.md) says under 25, and add `--accept-installer-eula` only after the user's "I accept". |
| a check: `selftest media`, `runtime verify --deep` or `gptk verify --repair` | Ask, run it, report what it found, then collect again. |
| a step for the user (for example code 12 for Rosetta, 13 for GPTK, 16 for Files & Folders) | Explain it with [hands-on.md](hands-on.md) and the exact command; launch again after the user says it is done. |
| wait (`first-run-translation`) | The first start after an engine install can take about two minutes while Rosetta translates the media libraries. Launch once more without changing anything. |
| stop (`anti-cheat-exit`) | A plain verdict: the anti-cheat refuses Wine. No way around it is offered. |
| the store route (`steam-required`) | This copy wants the Steam client running. gameport's Steam route is best effort and cannot start this copy yet: say so and stop. |
| nothing | The list of known fixes ran out: stop as below. |

`game set`, `game fix` and `game deps` are not pre-approved, so the user also approves each one's permission
prompt.

## 4. Relaunch and compare

Launch again with exactly the same command as before, then ask "What do you see now?" with "Main menu", "Better,
not there yet", "Same as before" and "Worse". When the problem was not about reaching the menu (no sound, wrong
colours, controls), "Fixed" takes the place of "Main menu". The process, the window and the D3DMetal proof in the
result count too, but the user's answer decides. `--main-menu yes` records that the user saw the main menu, so
pass it only when they said so; a problem that is not about the menu never gets `--main-menu no`. `game confirm`
works while the game runs; an undo does not.

| Answer | Command | Then |
|---|---|---|
| Main menu | `game confirm <id> --main-menu yes` | Done: the change is kept. |
| Fixed (a problem not about the menu) | `game confirm <id> --keep` | Done: the change is kept; the recipe's main-menu verdict stays as it was. |
| Better, not there yet | `game confirm <id> --main-menu no` when the problem is reaching the menu, otherwise `game confirm <id> --keep` | The change is kept; with `--main-menu no` the menu is recorded as not reached yet. Collect again. |
| Same as before, or Worse | `game stop <id>` if the game still runs, then `game undo <id>` | The change is undone. Collect again. On 20 the undo puts a snapshot back: ask as [hands-on.md](hands-on.md) says under 20. |

If the CLI refuses a change with 94, an earlier change still waits for its verdict: launch, ask, and keep or undo
it as above (closing the game first for an undo) before anything new.

## 5. Stop

- On success: the user confirms the main menu.
- After 5 undone changes, or when `game diagnose` proposes nothing more: the CLI marks the recipe not-working.
  Tell the user plainly that the game does not run yet, give the evidence folder (`game logs <id> --path`), and
  list what is left as facts only: a later gameport, runtime or GPTK version; CrossOver, if they own it; and the
  community notes on AppleGamingWiki and AWACY (whose statuses describe Linux).
- Never propose: anti-cheat or DRM bypasses, cracks, Microsoft media DLLs (DirectX setup, `mf`, native mfplat),
  a Steam downgrade, turning off Gatekeeper or SIP, or editing files in the user's own game folder.
