# Curated recipes

A recipe says how gameport installs and runs one Windows game: which engine it needs, its launch arguments,
its settings and DLL overrides, the reversible file fixes it may use, its anti-cheat and DRM verdict, what was
verified and the history of kept and undone changes. The format is `gameport.recipe/1`; its schema is
`data/recipe-schema.json` and `gameport recipe validate FILE` checks a file against it.

Every ported game has its active recipe at `<root>/games/<id>/recipe.json`. This folder holds curated copies
that people may share. `port` uses one when the main program matches its fingerprint: the same file name, and
the same size, sha256 and file count wherever the recipe records them. It then takes the recipe's launch
arguments, its engine log switch, its settings and its fix definitions (never applied until you ask).

## What a recipe may hold

Names, sizes and hashes of files, never their contents, and nothing personal:

- no unix path, `~` or `$HOME`; game paths are relative to the game folder;
- no drive path outside `C:\Games\<Folder>` or the Windows users `crossover` and `Public`
  (`%USERPROFILE%`-relative paths are fine);
- no e-mail address, no URL with a query string, no key named like a password, token, secret, cookie or
  session, and no token-like or other high-entropy string outside a `*sha256` field;
- at most 64 KB.

Machine-local data (the source path, the bottle, the game folder in the bottle and the launcher) lives only in
`<root>/games/<id>/local.json` and is never exported. `{logdir_win}` in `launch.log_args` becomes the run's own
log folder inside the bottle, `C:\gameport\logs\<UTC>`.

## Fields

| Field | Meaning |
|---|---|
| `source` | `kind` (folder or installer), `store` and its ids, the game engine, and the `fingerprint` of the main program |
| `install` | `mode` (copy, or in-place on request) and the installer type |
| `engine` | `use` (default or an engine id), `min_runtime`, `min_gptk`, `requires` (`d3dmetal` when D3DMetal must render) and `tested_with` (set when the main menu was confirmed) |
| `bottle` | Windows version, sync mode, isolation and the dependencies kept |
| `launch` | the main program relative to the game folder, the working folder (`.` is the program's own folder), the arguments and the engine log switch |
| `settings`, `dll_overrides` | the keys `gameport game settings <id>` lists, as kept |
| `fixes` | reversible `move-aside` fixes: a glob relative to the game folder, whether it is applied, the files moved (path, size, sha256), and the signatures it is offered for |
| `verdict` | the inspection tier and its markers as `group:id` |
| `verification` | D3DMetal proven, window seen, main menu (unconfirmed, reached or not-reached) and what it was checked on |
| `status` | untested, unconfirmed, working or not-working |
| `history` | each kept or undone change, with the evidence |

## Adding a recipe

1. Port the game and work through `gameport game launch <id> --test --diagnose` and `game diagnose <id>` until
   you see its main menu, then run `gameport game confirm <id> --main-menu yes`.
2. `gameport game recipe <id> --export` writes a validated copy to `<root>/games/<id>/export/<id>.json`.
3. Read it, copy it here as `<id>.json`, and run `gameport recipe validate recipes/<id>.json`.

## desperados-3-demo.json

The example game, the GOG build of the Desperados III demo (Unity 2018.4.15f1, GOG product 1793058586,
FACTS unity-29, unity-30, spike-55). Everything in it was measured on the target Mac or comes from the cited
facts: the windowed arguments and the `-logFile` switch it ran with (spike-118, unity-40), D3DMetal's adapter
in its log and its image in vmmap (spike-120, spike-121), its window (spike-127), the 4,810-file preflight
checksum list (unity-49), and the GOG info and Steam API markers (compat-33, unity-50). Its main menu is not
yet confirmed on screen (spike-130), so `status` is `unconfirmed` and the exe's size and sha256 are left to the
port that confirms it. No file fix was needed: both boot videos decoded on this runtime (spike-125,
spike-126). The `boot-videos-aside` fix, the developer's own workaround for the intro videos (unity-03,
unity-05; renaming does not help, unity-06), stays unapplied and is offered only when a video signature
matches or the screen stays black.
