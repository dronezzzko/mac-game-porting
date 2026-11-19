# Tier C acceptance: ten minutes with your own games

**Status: pending.** Nobody has run this script yet. It is the part of gameport's acceptance that only you can
do (docs/SPEC.md R-VER-11, AC9): playing a game and judging what you see and hear. Run it after setup has
finished and the example game (the first game you ported, the one the Tier B run used) has its launcher.

You need about ten minutes, headphones or speakers, a mouse or trackpad, and a second Windows game you own:
its folder or its offline installer somewhere on this Mac, not inside another Wine bottle or a Steam library.

## Before you start (1 minute)

In Terminal, in the gameport folder:

```
bin/gameport doctor
bin/gameport game list
```

`doctor` should exit 0 (warnings are fine). Note the example game's id from `game list`; the steps below call
it `<id>`. Tier B ported it twice, once by path and once by prompt, so it may be listed twice: either copy will
do. The first copy's launcher is named after the game's title, and the second copy's has its id in brackets,
`<Title> (<id>).app`.

## Part 1: play the example game (about 6 minutes)

1. In Finder, open your home folder, then Applications, then Gameport, and double-click the example game's
   launcher. If macOS was updated since the last start, the first start may take about 2 minutes.
2. **Video:** the opening videos play with moving pictures, not a black or frozen screen.
3. **Audio:** you hear the videos' sound, and then the menu's music or sounds.
4. **Main menu:** the game's main menu appears.
5. **Mouse:** the pointer moves where you move it, and clicking a menu item selects it.
6. **Keyboard:** keys work in the game, for example Esc to go back in the menus and the game's movement or
   camera keys once you play.
7. **Play:** start or continue a game and play for about 3 minutes. Note whether the picture keeps up and the
   sound stays in step.
8. **Save:** save with the game's own save function, or play until it shows that it saved.
9. **Reload:** quit from the game's own menu, double-click the launcher again and load the save. Your progress
   is there.
10. Quit the game from its own menu, then record that the main menu was reached:

    ```
    bin/gameport game confirm <id> --main-menu yes
    ```

    While the game still runs, this stops with exit 92: quit it, or run `bin/gameport game stop <id>`, then run
    the command again.

## Part 2: port a second game by path (about 4 minutes, plus the copy)

1. In Terminal, in the gameport folder, start `claude`. Type `/gameport ` (with the space), drag the game's
   folder or installer from Finder into the window, and press Return. Typing or pasting its path also works.
2. Answer the skill's questions. If it opens the game's installer, finish the installer in its own window.
3. The port ends one of two ways, and both are valid results: a new launcher in `~/Applications/Gameport` with
   the game reaching its main menu, or a plain reason why gameport cannot run this game (a verdict such as an
   anti-cheat that refuses Wine, or an exit code). Note which one you got.
4. If you got a launcher, close the game, double-click the launcher once and check that the main menu appears.

## What to record

Copy this table into your report and fill in every row: yes, no, or a short note.

| Item | Result |
|---|---|
| macOS version and build (Apple menu > About This Mac) | |
| `bin/gameport doctor` exit code | |
| Part 1: opening videos show moving pictures | |
| Part 1: sound in the videos and in the menu | |
| Part 1: main menu reached | |
| Part 1: mouse moves and clicks | |
| Part 1: keyboard works in menus and in play | |
| Part 1: 3 minutes of play without a crash; how smooth it felt | |
| Part 1: saved, quit, relaunched and reloaded the save | |
| Part 2: folder or installer, and how you gave the path (drag, typed, pasted) | |
| Part 2: the skill's verdict | |
| Part 2: launcher made, and main menu reached from it | |
| Part 2: if it stopped, the exit code and the reason it gave | |
| Anything else that surprised you | |

For anything that did not work, also note the log folder that `bin/gameport game logs <id> --path` prints for
that game. Screenshots are welcome but optional. Logs and screenshots can show game content, so they stay on
your Mac: never commit them or paste them anywhere public.

## How to report

Paste the filled-in table, with a line that starts "Tier C results", into the Claude Code session in this
folder that is finishing gameport. That session records the results in its progress notes and changes the
status line at the top of this file to "passed" or "failed", with the date and the macOS build. If something
failed, `/gameport-troubleshoot <id>` can look at it afterwards; that is not part of the ten minutes.
