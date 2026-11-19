# Hands-on steps: exit codes 10-26

A code from 10 to 26 means gameport stopped at a step only the user can do, or at an answer only the user can
give. Nothing is lost: after the user acts, the same command (or the one named below) continues at the first
unfinished step. Say what happened in plain words, give the one exact action, then ask with AskUserQuestion
("Done, try again" or "Stop") before running the command again.

Rules for these steps:
- Commands for the user's Terminal run from the gameport folder, the repository whose `bin` folder holds the
  gameport tool. Write its absolute path in single quotes, with each `'` in it written as `'\''`, for example
  `cd '<gameport folder>' && ./setup`.
- Claude never runs `./setup`, `sudo` or a licence prompt, never types or asks for a password, and never sees an
  Apple Account, a store sign-in or a two-factor code.
- A licence flag or a `--confirm` is passed only after the user, in this session, chose the explicit yes in an
  AskUserQuestion that showed the licence scope and the path of its full text, or exactly what will be deleted
  or rolled back. A timeout, a dismissed question or an unclear answer is a no; then the user runs the command
  in Terminal.
- Never suggest turning off Gatekeeper, SIP or any other macOS protection.

## 10 NEEDS_ADMIN_PASSWORD
A setup step (installing Rosetta 2 or Homebrew) needs the Mac's administrator password. The user runs
`cd '<gameport folder>' && ./setup` in Terminal; it asks for the password once, in that Terminal window.

## 11 NEEDS_CLT_DIALOG
Apple's Command Line Tools are missing. They are installed only through Apple's own dialog, where the user reads
and agrees to Apple's licence: click Install, then Agree, and wait for it to finish (if the dialog is not open,
`./setup` opens it). Then the user runs `cd '<gameport folder>' && ./setup` again.

## 12 NEEDS_ROSETTA_LICENSE
Rosetta 2 is missing. Wine and D3DMetal are Intel (x86_64) code, so no game runs without it, and a macOS upgrade
can remove it. Installing it needs the administrator password and Apple's software licence agreement for Rosetta,
both in Terminal: the user runs `cd '<gameport folder>' && ./setup` and types yes at its licence prompt, or types
`./setup --agree-rosetta-license` there themselves. Apple lists its licence agreements at
https://www.apple.com/legal/sla/, the page that prompt names.

## 13 NEEDS_GPTK_IMAGE
Apple's Game Porting Toolkit libraries (D3DMetal) are not imported, and no image was found. Apple's download needs
the user's Apple Account sign-in, so no tool can fetch it. The user opens
https://developer.apple.com/games/game-porting-toolkit/, signs in, clicks "Download the evaluation environment for
Windows games", and leaves the `.dmg` in Downloads. Then it is imported: by the user in Terminal with
`bin/gameport gptk import '<dmg>'` (which shows Apple's licence and asks), or with `/gameport-update <dmg>`. Until
then a game still runs without D3DMetal, on DXVK for D3D10 and D3D11 or on Wine's vkd3d for D3D12, marked
provisional.

## 14 NEEDS_GPTK_LICENSE
Apple's licence for this Game Porting Toolkit image has not been accepted, so nothing was copied. Only the user
accepts it: in Terminal, `bin/gameport gptk import '<dmg>'` shows the licence and asks them to type accept; or a
skill that offers it asks through AskUserQuestion after showing the licence scope and the path of the full text.

## 16 NEEDS_FILES_ACCESS
macOS privacy protection denied access to Downloads, Desktop, Documents, or a removable or network volume. The
user allows the app they run Claude Code or gameport in (for example Terminal) under System Settings > Privacy &
Security > Files & Folders, or moves the game or image to another folder and gives its new path.

## 17 NEEDS_SCREEN_RECORDING
A screenshot was asked for, but the app gameport runs in has no Screen Recording permission. The user grants it
under System Settings > Privacy & Security > Screen & System Audio Recording.

## 18 NEEDS_STORE_SIGN_IN
Steam's sign-in window is open. The user signs in there, in Steam's own window. Then
`bin/gameport store steam status` reports the state.

## 19 NEEDS_INSTALLER_WINDOW
The game's installer is open in its own window on the Mac; that is where the user sees and accepts the vendor's
licence. The user finishes it there, then the port continues with `gameport port --resume <id>`. When a silent
install stalled on a dialog, the result lists the window titles to look for.

## 20 NEEDS_CONFIRMATION
A destructive action needs the user's own confirmation: deleting a game and its bottle (its saved games are
inside), removing a GPTK build or a runtime, uninstalling, or an undo that puts a snapshot back. The user runs the
command in Terminal and types the confirmation word there; or, only after the explicit yes described above, the
skill adds `--confirm <id>`.

`game undo <id>` stops with 20 when the change it reverts installed a dependency, moved the game to another Wine
runtime, or restored a snapshot (a `runtime rollback --game <id>` or `gptk rollback --game <id>` that undoes
such a switch stops the same way): the whole bottle goes back to the snapshot taken before that change, and the
saved games and other progress since then roll back with it. Nothing has changed yet. The result's `message`
names the change and when it was made, and the new snapshot that will keep the bottle as it is now. Ask with
AskUserQuestion, header "Undo": what rolls back, in those words, and that the saved games since then go back too;
options "Undo it" and "Not now", none marked as recommended. Only "Undo it" is a yes: then run the result's
`next_step.command` (`game undo <id> --confirm <id>`) with the CLI path and `--json --non-interactive`, and the
user approves its permission prompt. Its `kept_as` names the snapshot that holds the bottle as it was before the
undo; `game restore <id> <kept_as>` brings it back, a change asked first like any other. A timeout, a dismissed
question or an unclear answer is a no: nothing is undone, and the user can instead run
`cd '<gameport folder>' && bin/gameport game undo <id>` in Terminal and type the id there.

## 21 NEEDS_PATH
No game path was given. The user drags the game's folder or installer from Finder into the window, or pastes its
full path. Never search for it or suggest a folder.

## 22 NEEDS_CHOICE
Several candidates fit: main executables, GPTK images, or readings of a typed path. Offer the result's `choices`
through AskUserQuestion (up to four as options, best first; the rest by name through Other), then run the command
again with the chosen one: `--exe '<relpath>'` for a main executable, or the chosen exact path.

## 23 NEEDS_VISUAL_CHECK
The automatic checks passed (the window is up, and on D3DMetal its framework is mapped in the game and the
game's engine log, if it writes one, names no other adapter), and only a person can tell whether the main menu
is on screen. The result's `proof.level` says how much was seen: `two-signal` when the engine log also named
D3DMetal's own adapter, `images` otherwise. Ask what the user sees, then record it with
`gameport game confirm <id> --main-menu yes` or `gameport game confirm <id> --main-menu no`.

## 24 NEEDS_OPT_IN
Either the folder is inside another Wine prefix, bottle or Steam library (`data.foreign` names it), or links in
the game folder lead out of it (`data.links` lists them; a link that dangles or loops counts too). Say which one
it is: a link out of the folder is not another Wine prefix. In the first case, with the user's yes, run again
with `--allow-foreign-source`: the game is always copied, and gameport only reads from there and never writes to
it. In the second case, with the user's yes, the same flag leaves those links out of the copy; a game run in
place could still follow them out of its folder.

## 25 NEEDS_INSTALLER_EULA
A silent install needs the user's acceptance of the installer's own licence, and gameport has no copy of that
text before the installer runs. Use the installer's own window, the default. A user who wants silent mode types
`--silent --accept-installer-eula` in Terminal themselves.

A Windows dependency under someone else's terms (`game deps <id> add <verb>`: Microsoft's licences for corefonts
and vcrun2022, and for d3dcompiler_47 Microsoft's copyright with no licence text) also stops with 25, before
anything is installed. The result's `data.license` gives the terms' `name`, and their `url` and `text` when it
has them: where to read the terms, or that there is no text to read. Ask, header "Licence": what the dependency
is, its name, URL and text exactly as the result gives them, and that installing it accepts those terms; options
"I accept" and "Don't install", none marked as recommended. Only the answer "I accept" is acceptance: then run the
result's `next_step.command` (the same `game deps` call plus `--accept-installer-eula`) with the CLI path and
`--json --non-interactive`, and the user approves its permission prompt. A timeout, a dismissed question or an
unclear answer is a no: nothing is installed, and the user can instead run `game deps <id> add <verb>` in
Terminal and type `accept` at its prompt.

## 26 NEEDS_GUI_SESSION
This step needs the Mac's logged-in desktop: Apple's dialog, a launcher, a game window or an installer's window
cannot open over SSH. The user runs it on the Mac itself, in Terminal or Claude Code there; a port that stopped at
26 continues there with `gameport port --resume <id>`.
