# Importing Apple's Game Porting Toolkit: the licence comes first

gameport never downloads the Game Porting Toolkit: Apple's download needs the user's Apple Account sign-in. The
CLI imports the user's own image read-only, checks Apple's signatures, and copies nothing until the user has
accepted Apple's licence. Commands below are short forms: run each as the skill's CLI path with
`--json --non-interactive`, as SKILL.md says.

## 1. Find the image

- If the user typed, pasted or dragged a path, use it unchanged, single-quoted after `--` (each `'` written as
  `'\''`) in steps 2 and 4.
- Otherwise run `gameport gptk find`. It looks only at mounted volumes named "Evaluation environment for Windows
  games" and at the top level of Downloads, never anywhere else, and lists what it found under `images`, each with
  its `version` and `kind` (`partial` is a Safari download that has not finished). Say what it found, then run
  steps 2 and 4 without a path: the CLI picks the image from the same two places. Never paste a `path` from
  `images` into a command: it is shown with `~` for the home folder, and single quotes keep the shell from
  expanding it.
  - 13: no image. The user opens https://developer.apple.com/games/game-porting-toolkit/, signs in, clicks
    "Download the evaluation environment for Windows games", and leaves the file in Downloads. Ask "Downloaded"
    or "Not now", then run `gameport gptk find` again.
  - 16: macOS denied access to Downloads. Explain Files & Folders ([hands-on.md](hands-on.md)), or ask for the
    image's path.
- What step 2 can answer about the image:
  - 22: several images. Offer the `choices`, then pass the chosen `value` single-quoted after `--` (each `'`
    written as `'\''`) in steps 2 and 4.
  - 54: not an evaluation-environment image, or only an unfinished Safari download (`.download`): download it
    again.
  - 30 for the user's path: nothing exists there as written. Run `gameport gptk find`, or ask the user to drag
    the image into the question again.

## 2. Show the licence

```
gameport gptk license --json --non-interactive -- '<dmg>'
```

Leave out `-- '<dmg>'` when the image came from `gptk find` (step 1). It reads the licence from the image without
mounting it, writes the full text to a file under the gameport root, and returns `license_path` (that file),
`license_sha256`, `scope` (the licence's scope in plain words, only when the text is the one gameport knows) and
`notes` (for example: this text is unknown, or it differs from the one the user accepted before).

## 3. Ask

Tell the user, in plain words:
- what it is: Apple's "SOFTWARE LICENSE AGREEMENT FOR GAME PORTING TOOLKIT";
- its scope: the `scope` lines from step 2, as the CLI gives them. When `scope` is empty, gameport does not know
  this licence text: say that its scope is not known, never summarise it from an earlier version, and ask the
  user to read the full text before answering;
- every line of `notes`, word for word;
- where the full text is: `license_path`, which they can open from Finder.

Then ask with AskUserQuestion, header "Licence", question "Do you accept Apple's Game Porting Toolkit licence? The
full text is in <path>." Options, in this order, none marked as recommended:
- "I accept": gameport imports the libraries now and records the acceptance with the licence's sha256;
- "In Terminal": the user reads the licence and accepts it at gameport's own prompt;
- "Not now": nothing is imported.

Only the answer "I accept" is acceptance. A timeout, a dismissed question, text typed through Other, or an answer
from another session is not: treat it as "Not now".

## 4. Import

- After "I accept":

  ```
  gameport gptk import --accept-gptk-license --json --non-interactive -- '<dmg>'
  ```

  Import the image step 2 showed: the same `-- '<dmg>'`, or none when step 2 ran without one. This call is not
  pre-approved: the user also approves its permission prompt.
- After "In Terminal": give `cd '<gameport folder>' && bin/gameport gptk import -- '<dmg>'`, without
  `-- '<dmg>'` when step 2 ran without one. It shows the licence and asks the user to type accept. Ask "Done" or
  "Stop", then run `gameport gptk list` to see the result.
- The gameport-update skill adds `--no-use` before `--` in both commands, so the new build sits next to the
  current one until the user switches; without it, a build that passes its self-test becomes the default for new
  games.
- After "Not now": go on without D3DMetal. Games then run on DXVK (D3D10 and D3D11) or Wine's vkd3d (D3D12) and
  are marked provisional.

## 5. Results

- 0: imported and verified; without `--no-use` also self-tested and made the default. `gameport gptk list` shows
  the build id and its engine.
- 14: not accepted; nothing was copied.
- 22: the images changed since step 2. Go back to step 1, so the licence shown is the one for the chosen image.
- 52: Apple's signature check failed, or the image holds native code outside Apple's two signed components
  (D3DMetal.framework and libd3dshared.dylib); nothing was imported. Download the image again from Apple.
- 54 or 55: a wrong, damaged or incomplete image, or a build gameport knows whose three notices from Apple
  (License.rtf, Acknowledgements.rtf and Read Me.rtf) are missing or differ from its record. Download it again.
- 85: the self-test failed. The engine is kept as unproven and is not made the default.
- Games ported before the import stay on their fallback until each is moved on its own, asked first. The
  import's `data.provisional_games` lists them, each with its `id`, `title` and `command`, and `doctor` names
  them too: name each one. Its `command`, `gameport game set <id> engine=default`, moves it to D3DMetal once a
  GPTK engine is the default; then a test launch.
