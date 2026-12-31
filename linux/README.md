# NFL Football 4 on Linux

This is inspired by Jim Kitchen. The game runs on Linux with speech, keyboard and sound as on Windows. It is made for Sona Linux, the NixOS desktop for blind people. Other Linux desktops with Speech Dispatcher should work too, but they are not tested.

## Install it

With Nix, in a folder with this repository's files:

    nix-build -E 'with import <nixpkgs> { config.allowUnfree = true; }; callPackage ./package.nix { }'
    ./result/bin/nfl-football-4

The package puts "NFL Football 4" in the Games part of the menu. The command is `nfl-football-4`.

## Speech

The game speaks through Speech Dispatcher, the speech system of the Linux desktop. The package brings only the game; Speech Dispatcher and its voices are the ones of your system. There is no other output to choose.

- With nothing chosen, everybody speaks with your own Speech Dispatcher voice, at your own rate. On Sona that is OpenEVV.
- F12 gives every speaker a voice: the announcer, the quarterbacks, the punters, the color analyst, the sideline reporter and the referee. The list has the English voices of every speech engine Speech Dispatcher has, engine by engine.
- At the first game the analyst, the reporter and the referee get voices of their own by themselves, a second man, a woman and a third man where the engine has them.
- F11 changes the volume of each speaker, the Control key the rate, and F9, Speech settings, the pitch.
- The referee has no public-address sound on Linux, because Speech Dispatcher plays the speech itself. The click of his microphone is there.

## With a screen reader

Leave Linda or Orca running. Linda says the title of the game's window when it comes to the front; Orca says nothing there, because it does not know windows of this kind. After that the game speaks for itself, first its welcome. The arrows, Enter, Escape, the letters, the digits and F1 to F12 all reach the game; only the screen reader's own commands (with Insert or Caps Lock) stay with the screen reader.

The keypad belongs to the screen reader's review commands, so use the arrow keys beside it.

If the screen reader says letters or keys over the game, put it to sleep for this window: Linda with Linda+Shift+S (laptop keys: Linda+Shift+Z).

## Your files

- `~/.config/nfl-football-4`: `settings.txt`
- `~/.local/share/nfl-football-4`: saved games, the franchise, and your own sounds, names and commercials (F9, Speech settings, "Open the folder with your saved games, sounds and names")
- `~/.local/state/nfl-football-4/logs`: the logs

The folders move with `XDG_CONFIG_HOME`, `XDG_DATA_HOME` and `XDG_STATE_HOME`. `NFL4_DATA_DIR` puts everything in one folder. The other documents name the Windows folder `%APPDATA%\Kitchensinc Revival\NFL Football 4`; it means the second folder of this list, and the first one for `settings.txt`. A saved game or a franchise from Windows can be copied into the second folder.

## The sounds

The game has all its sounds, Jim Kitchen's 26 original files among them, as on Windows. Those files are not under the MIT License ([SOUNDS_NOTICE.txt](../SOUNDS_NOTICE.txt)), so Nix counts the package as unfree, and `allowUnfree` is in the command above.

A package that is wholly under the MIT License can be built too. The game's own code then makes sounds for the same events ([freesounds.py](../game/src/nfl4/audio/freesounds.py)), so nothing is silent:

    nix-build -E 'with import <nixpkgs> { }; callPackage ./package.nix { withOriginalSounds = false; }'

Your own sound files work in both, as on Windows.

## How it is tested

GitHub Actions ([nix.yml](../.github/workflows/nix.yml)) builds the package without the internet, runs the test suite on Linux, and plays the installed game by keyboard on a desktop without a screen: the window, the speech through a real Speech Dispatcher, and the keys with Orca and with Linda running. The parts are in `linux/ci`.
