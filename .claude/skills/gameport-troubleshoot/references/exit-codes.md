# gameport exit codes

Every gameport command ends with one of these codes. With `--json`, its one JSON object on stdout carries the same
`code` and `name`, plus `message`, `next_step` (`text`, `command`, `url`), `choices` and `log`. Branch on `code`,
show `next_step.text`, and offer `choices` through AskUserQuestion. Codes 10-26 are steps only the user can do:
[hands-on.md](hands-on.md) explains each one in plain words.

The table below is the output of `gameport help exit-codes --markdown`, which renders data/exit-codes.json.
tests/unit/test_skills.py fails when it no longer matches; to refresh it, replace the table with that output in all
five skills.

| Code | Name | Class | Raised when | Next step |
|---|---|---|---|---|
| <a id="exit-0"></a>0 | `OK` | — | success, including a valid `--dry-run` | None needed. |
| <a id="exit-1"></a>1 | `INTERNAL` | bug | unexpected exception | This is a gameport bug. Please report it and attach the log file named above. |
| <a id="exit-2"></a>2 | `USAGE` | input | bad flags or arguments | Check the command's options with `gameport <command> --help`. |
| <a id="exit-3"></a>3 | `PENDING` | check | `--check` found work, or a plan needs approval in a non-interactive run without `--yes` | Rerun without `--check` to do the work, or add `--yes` to approve the plan shown. |
| <a id="exit-10"></a>10 | `NEEDS_ADMIN_PASSWORD` | hands-on | a root step is pending, `sudo -n true` fails, and there is no TTY or `SUDO_ASKPASS` | Run `./setup` in Terminal; it asks for your password once. |
| <a id="exit-11"></a>11 | `NEEDS_CLT_DIALOG` | hands-on | the Command Line Tools are missing, and either the run is non-interactive or Apple's dialog is open | Click Install in Apple's dialog and agree, then run `./setup` again. |
| <a id="exit-12"></a>12 | `NEEDS_ROSETTA_LICENSE` | hands-on | Rosetta is missing and its licence is not accepted | Run `./setup` in Terminal and accept Rosetta's licence at the prompt, or type `./setup --agree-rosetta-license` yourself. |
| <a id="exit-13"></a>13 | `NEEDS_GPTK_IMAGE` | hands-on (Apple sign-in) | no Game Porting Toolkit image was found | Sign in on Apple's Game Porting Toolkit page, click "Download the evaluation environment for Windows games", then run `gameport gptk import <dmg>`. |
| <a id="exit-14"></a>14 | `NEEDS_GPTK_LICENSE` | hands-on | the Game Porting Toolkit licence is not accepted | Run `gameport gptk import <dmg>` in Terminal and accept the licence at the prompt, or type `--accept-gptk-license` yourself. |
| <a id="exit-16"></a>16 | `NEEDS_FILES_ACCESS` | hands-on (privacy) | macOS denied access (EPERM) to a protected place: Downloads, Desktop, Documents, removable or network volumes | Allow the app you run gameport from in System Settings > Privacy & Security > Files & Folders, or move the file to another folder. |
| <a id="exit-17"></a>17 | `NEEDS_SCREEN_RECORDING` | hands-on (privacy) | a screenshot was requested and the Screen Recording preflight is false | Grant Screen & System Audio Recording to the app you run gameport from in System Settings > Privacy & Security. |
| <a id="exit-18"></a>18 | `NEEDS_STORE_SIGN_IN` | hands-on (store) | the store's sign-in window is up | Sign in in the Steam window, then run `gameport store steam status`. |
| <a id="exit-19"></a>19 | `NEEDS_INSTALLER_WINDOW` | hands-on | an installer window is open in a non-interactive run, or a silent run stalled on a visible dialog | Finish the installer window, then run `gameport port --resume <id>`. |
| <a id="exit-20"></a>20 | `NEEDS_CONFIRMATION` | hands-on | a destructive action without a confirmation typed at a terminal | Run the command in Terminal and type the confirmation word, or type `--confirm <id>` yourself. |
| <a id="exit-21"></a>21 | `NEEDS_PATH` | input | `port` or `inspect` with no path in a non-interactive run | Pass the game folder or installer: drag it from Finder. |
| <a id="exit-22"></a>22 | `NEEDS_CHOICE` | input | several candidates (main executables, images, readings of a path); the JSON lists them under `choices` | Pick one of the choices: pass `--exe <relpath>` or the exact path. |
| <a id="exit-23"></a>23 | `NEEDS_VISUAL_CHECK` | hands-on | automatic checks passed, and only a person can confirm the main menu | Look at the game window, then run `gameport game confirm <id> --main-menu yes` (or `--main-menu no`). |
| <a id="exit-24"></a>24 | `NEEDS_OPT_IN` | input | the source is inside another Wine prefix, bottle or Steam library, or links in the game folder lead outside it, dangle or loop | Add `--allow-foreign-source`: a game inside another prefix or library is then always copied, and a copy leaves out the links that lead outside the game folder. |
| <a id="exit-25"></a>25 | `NEEDS_INSTALLER_EULA` | hands-on | `--silent`, or a Windows dependency that comes under a licence, without the user's acceptance of that licence | Use the installer's own window, or type `--accept-installer-eula` yourself; for a dependency, typing `accept` at its prompt in Terminal also accepts. |
| <a id="exit-26"></a>26 | `NEEDS_GUI_SESSION` | hands-on | a step needs a logged-in desktop (Aqua) session: the Command Line Tools dialog, a launcher, a game or an installer's window | Run it from the Mac's desktop session, not over SSH. |
| <a id="exit-30"></a>30 | `PATH_NOT_FOUND` | path | no reading of the input exists; all readings tried are listed | Check the path, or drag the folder or installer into the window again. |
| <a id="exit-31"></a>31 | `PATH_UNSUPPORTED` | path | `.app`, `.dmg`, `.iso`, an archive, a `.bin` installer part, any other file that is not an `.exe` or `.msi` (a document, a `.dll`, a script), a Windows path, or a name with a newline or invisible characters | Mount or extract it first, pass the `setup_*.exe` itself, give the game's folder or its `.exe`, or give the macOS path. |
| <a id="exit-32"></a>32 | `PATH_NO_PERMISSION` | path | the file permissions deny access (EACCES) | Check the permissions with `ls -ld <path>`. |
| <a id="exit-33"></a>33 | `PATH_FORBIDDEN` | path | `/`, the home folder itself, `/Users`, `/Applications`, `/System`, `/Library`, `/Volumes`, the gameport root, a folder that holds it, or a bottle; more than 200,000 files | Give the game's own folder. |
| <a id="exit-34"></a>34 | `NO_WINDOWS_GAME` | path | a folder with no Windows `.exe` or `.msi` in it, or an `.exe` or `.msi` without its header | Give the folder or installer that holds the game's Windows `.exe`; the message lists what was found. |
| <a id="exit-35"></a>35 | `VERDICT_BLOCKED` | verdict | Riot Vanguard, EA Javelin, Ricochet, or an AWACY "Denied" match by store id | This game's anti-cheat refuses to run under Wine; gameport never offers a bypass. |
| <a id="exit-36"></a>36 | `SOURCE_CHANGED` | copy | the file count or bytes differ after the copy | Close whatever updates the game folder, then rerun. |
| <a id="exit-37"></a>37 | `INPLACE_CONFLICT` | copy | a file fix was requested on an in-place game | Port the game again in copy mode. |
| <a id="exit-38"></a>38 | `GAME_UNSUPPORTED` | verdict | an ARM64 PE, or a 16-bit or DOS executable | gameport has no route for this kind of executable. |
| <a id="exit-39"></a>39 | `WRITE_REFUSED` | guard | the write guard refused a path outside the allowed set (a bug class, reported explicitly) | Nothing was written. This is a gameport bug: please report it with the log file. |
| <a id="exit-40"></a>40 | `HOST_UNSUPPORTED` | host | not arm64; macOS older than 15; run as root | Use an Apple silicon Mac with macOS 15 or later, and run gameport as your own user, not as root. |
| <a id="exit-41"></a>41 | `ROSETTA_UNAVAILABLE` | host | the Rosetta install failed, or Rosetta is still missing afterwards | Read the softwareupdate output in the log, then run `./setup` again. |
| <a id="exit-42"></a>42 | `CLT_UNAVAILABLE` | host | the Command Line Tools, their python3 (3.9 or later) or clang are still missing after the install | Install Apple's Command Line Tools with `xcode-select --install`, then run `./setup` again. |
| <a id="exit-43"></a>43 | `HOMEBREW_FAILED` | host | brew is missing or broken, or a formula install failed | Run `brew doctor`, or rerun setup with `--no-homebrew`. |
| <a id="exit-44"></a>44 | `DISK_SPACE` | host | the free-space check failed, or the disk filled up (ENOSPC) | Free the space named above on that volume, then rerun. |
| <a id="exit-45"></a>45 | `ROOT_UNSUITABLE` | host | the root is not on a local, writable APFS or HFS+ volume, is inside iCloud Drive, `~/Desktop`, `~/Documents` or the gameport folder, is or holds the home folder, its path contains a newline, `"` or `\`, or it is an existing folder that holds files gameport did not leave there (or cannot be read) | Move the files listed above out of that folder, or choose another root with `--root`: a new or empty folder on a local APFS volume. |
| <a id="exit-46"></a>46 | `NOT_ADMIN_ACCOUNT` | host | the account is not in the admin group (`dseditgroup` rc 67) | Ask an administrator to run `./setup`. |
| <a id="exit-50"></a>50 | `NETWORK` | download | curl failed after retries (the `.part` file is kept), or an `--offline` run found a pinned archive in neither the download cache nor DIR | Rerun to resume the download. Only setup's Wine runtime and llvm-mingw archives can come from files you already have, with `./setup -- --offline DIR`. |
| <a id="exit-51"></a>51 | `CHECKSUM_MISMATCH` | trust | the size or sha256 differs from the pin | The partial file was deleted. Rerun, and report it if it happens again. |
| <a id="exit-52"></a>52 | `SIGNATURE_INVALID` | trust | the Apple code requirement fails (codesign rc 1 or 3); native code in a GPTK image outside Apple's two signed components (54 when that code has no x86_64 slice); wrong package signer or team; invalid Authenticode | Nothing was imported. Download the file again from its vendor. |
| <a id="exit-53"></a>53 | `QUARANTINE_BLOCKED` | trust | a quarantined executable under the gameport root does not match its manifest hash, or Gatekeeper rejects a file gameport built | Run `gameport setup --repair`. |
| <a id="exit-54"></a>54 | `GPTK_IMAGE_INVALID` | trust | not an evaluation-environment image, wrong layout, major version not 4, nested image missing, native code in `redist/lib` without an x86_64 slice, links in `redist/lib` that lead outside it, a known build whose three notices are missing or differ from `data/gptk-builds.json`, or a Safari `.download` partial | Download the evaluation environment image again from Apple. |
| <a id="exit-55"></a>55 | `IMAGE_ATTACH_FAILED` | trust | `diskutil image attach` and the hdiutil fallback both failed | Download the image again: it is corrupt or incomplete. |
| <a id="exit-56"></a>56 | `RUNTIME_INCOMPATIBLE` | trust | ntdll lacks `__wine_unix_call_dispatcher`, winemac lacks `_macdrv_functions`, wrong architecture, the media plugins are missing, or links in the archive lead outside it | Use a pinned runtime that is GPTK-capable (`gameport runtime list`). |
| <a id="exit-57"></a>57 | `UNPINNED_ARTIFACT` | trust | a local archive or runtime that is not in `pins.json` | Use a runtime pinned in `data/pins.json` (`gameport runtime list`). |
| <a id="exit-80"></a>80 | `WINE_FAILED` | ops | wineboot or wineserver error, or a failed isolation check | Read the log excerpt above, then run `gameport game show <id>`. |
| <a id="exit-81"></a>81 | `INSTALLER_FAILED` | ops | an installer error code (Inno 1, 3, 4, 7, 8; 2 or 5 mean cancelled), or no new executable | Read the installer log named above, then rerun without `--silent`. |
| <a id="exit-82"></a>82 | `DEPENDENCY_FAILED` | ops | a winetricks verb or a bundled redistributable failed | Read the winetricks log named above. |
| <a id="exit-83"></a>83 | `LAUNCH_FAILED` | ops | the game exited early with a failure signature, or showed no window before the deadline | Run `gameport game diagnose <id>`. |
| <a id="exit-84"></a>84 | `RENDER_UNPROVEN` | ops | d3dmetal was required, but D3DMetal is not proven: it is not mapped in the game, or the game's engine log names another adapter (a self-test needs both proof signals) | Run `gameport game diagnose <id>`. |
| <a id="exit-85"></a>85 | `SELFTEST_FAILED` | ops | a D3D11, D3D12 or media self-test failed, or the test programs failed to build | Run `gameport selftest <api> --keep-bottle` and read its log. |
| <a id="exit-86"></a>86 | `TIMEOUT` | ops | a deadline passed (installer, wineboot, Steam bootstrap) | Rerun the same command to resume. |
| <a id="exit-87"></a>87 | `LAUNCHER_FAILED` | ops | clang, codesign or the Info.plist write failed; or the launcher could not spawn the tool | Read the clang, codesign or plist error in the log, then run `gameport game launcher <id> create` again. |
| <a id="exit-88"></a>88 | `FILE_CHANGE_FAILED` | ops | a reversible move or restore failed its hash check | Run `gameport game fix <id> list`. |
| <a id="exit-89"></a>89 | `COPY_VERIFY_FAILED` | ops | a GPTK, runtime or game copy does not match its source, or Apple's notices beside a GPTK copy or an engine were lost or changed | A copy that failed while it was being made was already discarded, so a rerun starts clean. A damaged runtime or engine is repaired by the command given here: `gameport runtime verify <id> --repair`, or `gameport gptk verify <id> --repair`, which also puts back an engine's lost or changed notices. A damaged GPTK copy needs its image imported again. |
| <a id="exit-90"></a>90 | `STATE_INVALID` | state | manifest or journal unreadable, a newer layout, or a damaged launcher plist | Run `gameport doctor --deep`. |
| <a id="exit-91"></a>91 | `LOCKED` | state | another gameport operation is running, or a launch still holds the bottle while its wineserver is down (for example while a launcher's alert is open) | Wait for the other gameport command or the launch to finish, then rerun. |
| <a id="exit-92"></a>92 | `BOTTLE_BUSY` | state | the bottle's wineserver is up (`wineserver -k0` probe), also while a game started from its Finder launcher runs | Quit the game, or run `gameport game stop <id>`. |
| <a id="exit-93"></a>93 | `NOT_FOUND` | state | unknown game, bottle, runtime or GPTK id; no engine installed or chosen as the default yet; or the launcher cannot find the tool (also when the gameport folder was moved) | List what exists with `gameport game list` (or `runtime list`, `gptk list`), or run `./setup` again. |
| <a id="exit-94"></a>94 | `CONFLICT` | state | the target exists and is not owned, or is still in use; or a change is pending without a verdict | Move the existing item away or choose another name; keep or undo a pending change before the next one. |
| <a id="exit-95"></a>95 | `UNINSTALL_INCOMPLETE` | state | some entries remain | Remove the entries listed above by hand, or rerun `gameport uninstall`. |
| <a id="exit-96"></a>96 | `NOTHING_TO_UNDO` | state | no earlier state in the history or ledger | Nothing to undo: `gameport game history <id>` lists the recorded changes. |
| <a id="exit-97"></a>97 | `RECIPE_INVALID` | state | a recipe fails schema or privacy validation | Fix the failing keys listed above. |
| <a id="exit-100"></a>100 | `STORE_RUNTIME_UNSUPPORTED` | store | the Steam route on a runtime other than winecx-gptk 4.8.3 or later | Use the default winecx-gptk 4.8.3 (or later) engine for the Steam bottle. |
| <a id="exit-101"></a>101 | `STORE_INSTALL_FAILED` | store | `SteamSetup.exe /S` left no `steam.exe` or `uninstall.exe` | Read the installer log named above. |
| <a id="exit-102"></a>102 | `STORE_BOOTSTRAP_FAILED` | store | a webhelper crash loop, or no sign-in window by the deadline | Run `gameport store steam start` again; it tries the next rung of the retry ladder. |
| <a id="exit-130"></a>130 | `INTERRUPTED` | signal | SIGINT (Ctrl-C): images detached, lock released, journal marked | Rerun the same command to resume. |
| <a id="exit-143"></a>143 | `TERMINATED` | signal | SIGTERM: images detached, lock released, journal marked | Rerun the same command to resume. |
