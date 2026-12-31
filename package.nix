# NFL Football 4 for Linux, as a Nix package:   pkgs.callPackage ./package.nix { }
#
# The game has all its sounds, as on Windows. Everything it installs is under
# the MIT License but Jim Kitchen's 26 original wav files (game/assets/sounds):
# SOUNDS_NOTICE.txt says how they come to be here. So Nix has to be told that
# such packages are allowed (config.allowUnfree).
#
#   pkgs.callPackage ./package.nix { withOriginalSounds = false; }
#
# builds the game without those files, all of it under the MIT License. It gets
# sounds of its own for the same events, which its own code makes while the
# package is built (nfl4.audio.freesounds).
{
  lib,
  stdenvNoCC,
  python3,
  speechd-minimal,
  xdg-utils,
  makeWrapper,
  makeDesktopItem,
  copyDesktopItems,
  desktop-file-utils,
  withOriginalSounds ? true,
}:

let
  python = python3.withPackages (ps: [
    ps.pygame-ce
    ps.audioop-lts
    ps.pyxdg # speechd's Python module needs it
  ]);
  # Speech Dispatcher's Python client and nothing else of it: the server and
  # its voices are the system's
  speechd = "${speechd-minimal}/${python3.sitePackages}";
  # the version is the program's own
  version = lib.head (
    lib.concatMap (line: lib.optionals (lib.hasPrefix "VERSION = " line) (builtins.match ''VERSION = "([0-9.]+)".*'' line)) (
      lib.splitString "\n" (builtins.readFile ./game/src/nfl4/__init__.py)
    )
  );
in
stdenvNoCC.mkDerivation {
  pname = "nfl-football-4";
  inherit version;

  # only what the package is made from
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions (
      [
        ./LICENSE
        ./SOUNDS_NOTICE.txt
        ./game/src/nfl4
        ./game/assets/data
        ./game/assets/sounds_nx
        ./game/CUSTOMIZE.md
        ./game/PLAYS_GUIDE.md
        ./game/README_keys.md
        ./linux/README.md
        ./game/README_nfl_rules_and_franchise.md
      ]
      ++ lib.optional withOriginalSounds ./game/assets/sounds
    );
  };

  nativeBuildInputs = [
    makeWrapper
    copyDesktopItems
    desktop-file-utils
  ];

  desktopItems = [
    (makeDesktopItem {
      name = "nfl-football-4";
      desktopName = "NFL Football 4";
      genericName = "Audio football game";
      comment = "Football game played by keyboard and speech, for blind players";
      exec = "nfl-football-4";
      categories = [
        "Game"
        "SportsGame"
      ];
      keywords = [
        "football"
        "audio game"
        "accessible"
        "blind"
      ];
      startupWMClass = "nfl-football-4";
    })
  ];

  buildPhase = ''
    runHook preBuild
    # NVDA's client is for Windows
    rm -r game/src/nfl4/speech/nvda_client
  ''
  + lib.optionalString (!withOriginalSounds) ''
    PYTHONPATH=game/src PYTHONDONTWRITEBYTECODE=1 ${python.interpreter} -m nfl4.audio.freesounds game/assets/sounds_free
  ''
  + ''
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    share=$out/share/nfl-football-4
    mkdir -p "$share" "$out/share/doc/nfl-football-4"
    cp -r game/src game/assets "$share/"
    cp LICENSE SOUNDS_NOTICE.txt game/*.md "$out/share/doc/nfl-football-4/"
    cp linux/README.md "$out/share/doc/nfl-football-4/README-Linux.md"
    ${python.interpreter} -m compileall -q --invalidation-mode unchecked-hash "$share/src"

    # -P: nothing is imported from the folder it is started in
    makeWrapper ${python.interpreter} "$out/bin/nfl-football-4" \
      --add-flags "-P -m nfl4" \
      --prefix PYTHONPATH : "$share/src:${speechd}" \
      --set PYTHONNOUSERSITE 1 \
      --suffix PATH : ${lib.makeBinPath [ xdg-utils ]}
    runHook postInstall
  '';

  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    desktop-file-validate "$out/share/applications/nfl-football-4.desktop"
    PYTHONPATH="$out/share/nfl-football-4/src:${speechd}" HOME=$TMPDIR \
      ${python.interpreter} -P ${./linux/ci/check_package.py} ${if withOriginalSounds then "original" else "free"}
    # the program itself: with no display it says so and ends
    HOME=$TMPDIR "$out/bin/nfl-football-4" 2> said || true
    cat said
    grep -q "needs a desktop session" said
    runHook postInstallCheck
  '';

  meta = {
    description = "Football game played by keyboard and speech, for blind players";
    longDescription = ''
      An audio game loosely inspired by Jim Kitchen's N.F.L. football version 4:
      seasons, a franchise, playbooks and a radio crew that calls every play. It
      speaks through Speech Dispatcher, with a voice of your choice for each
      speaker, and is played with the keyboard alone.
    '';
    homepage = "https://github.com/joshknnd1982/nfl-football-4-audio-game";
    license = [ lib.licenses.mit ] ++ lib.optional withOriginalSounds lib.licenses.unfreeRedistributable;
    mainProgram = "nfl-football-4";
    platforms = lib.platforms.linux;
  };
}
