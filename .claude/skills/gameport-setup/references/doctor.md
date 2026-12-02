# Doctor results, and where each fix happens

`doctor` checks, in dependency order: the host (macOS version, Apple silicon, memory, desktop session, free
space), the gameport root, the Command Line Tools with their python3 and clang, Rosetta 2, Homebrew and
winetricks, each Wine runtime, each GPTK build and engine, the media (GStreamer) plugins, the Windows test programs
and the launcher binary, each bottle and launcher, and the privacy permissions (information only). Each check has
an `id`, a `status` (ok, warn, fail or skip), a `version`, a `source` and a `next_step`. doctor exits with the
code of the first failing check; warnings fail only with `--strict`. Work on that first failure only, then run
doctor again. Commands here are short forms: run each as the skill's CLI path with `--json --non-interactive`.

If the CLI cannot start at all (the shell wrapper exits 42 and says the Command Line Tools are not installed, or
prints no JSON), nothing is set up yet: the user runs `cd '<gameport folder>' && ./setup` in Terminal.

| Code | What failed | Who fixes it, and how |
|---|---|---|
| 0 | Nothing. | Report that the Mac is ready, and list any warnings. |
| 10, 11, 12, 41, 42, 43 | The administrator password, the Command Line Tools, Rosetta 2 or Homebrew. | The user, in Terminal: `cd '<gameport folder>' && ./setup` ([hands-on.md](hands-on.md) says what they will see). |
| 46 | This account is not an administrator. | An administrator runs `./setup`. |
| 40 | Not an Apple silicon Mac, macOS older than 15, or run as root. | Stop: gameport cannot run here. As root, the user runs it as their own user instead. |
| 44 | Free space. | The user frees the space the result names on that volume. |
| 45 | The gameport root is unsuitable (not on a local APFS or HFS+ volume, inside iCloud Drive, Desktop, Documents or the repository, or with a newline, `"` or `\` in its path), or it is an existing folder that holds files that are not gameport's, which `evidence` lists. | The user moves those files out of the folder, or chooses another root on a local APFS volume and runs the setup command the result names, in Terminal. |
| 13, 14 | The GPTK image or its licence. | [gptk-import.md](gptk-import.md). |
| 16, 26 | Files & Folders, the desktop session. | The user, as [hands-on.md](hands-on.md) says. |
| 50, 51, 52 | A download failed, a checksum did not match, or a signature is invalid. | The user runs `./setup` again in Terminal: a download resumes, and a mismatching file was already deleted. |
| 53 | A quarantined file under the root does not match its record, or Gatekeeper rejects a file gameport built. | The user runs `cd '<gameport folder>' && bin/gameport setup --repair` in Terminal. |
| 54, 55 | The GPTK image is wrong, damaged or incomplete. | The user downloads it again from Apple; then [gptk-import.md](gptk-import.md). |
| 56, 57 | A runtime that is not GPTK-capable, or not pinned. | `gameport runtime list`; moving to a pinned runtime belongs to `/gameport-update`. |
| 85 | A self-test failed. | Ask, then run the failed test again with its bottle kept, for example `gameport selftest d3d12 --keep-bottle` (or `d3d11`, `media`, `all`), and report what its log says. |
| 90 | The state is unreadable or newer than this checkout. | `gameport doctor --deep`, then report its findings; never edit state files by hand. |
| 91 | Another gameport command is running. | Wait, then run doctor again. |
| 93 | Something gameport needs is missing. | The user runs `./setup` again in Terminal. |
| any other | | [exit-codes.md](exit-codes.md). |

Before handing `./setup` over, `gameport setup --dry-run` shows what it would do, and `gameport setup --check`
exits 3 while work is pending and 0 when none is; neither changes anything. Both read the opt-outs the user
chose once from config.json, so after `--no-gptk` or `--no-homebrew` a plain `./setup` and `setup --check` keep
that choice and report nothing pending for it (doctor: the `gptk` warning "you chose --no-gptk", the
`homebrew` skip "not used (--no-homebrew)"). `./setup --with-homebrew` ends the Homebrew opt-out; importing an
image ([gptk-import.md](gptk-import.md)) ends the GPTK one.
