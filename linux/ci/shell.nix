# What the tests on GitHub Actions need (.github/workflows/nix.yml): the game's
# Python with pytest, Speech Dispatcher, and a small desktop without a screen.
{ pkgs ? import <nixpkgs> { } }:

let
  python = pkgs.python3.withPackages (ps: [
    ps.pygame-ce
    ps.audioop-lts
    ps.pyxdg
    ps.pytest
    ps.pytest-timeout
  ]);
in
pkgs.mkShellNoCC {
  packages = [
    python
    pkgs.speechd
    pkgs.espeak-ng
    pkgs.pulseaudio # an output that is no device, to record real voices
    pkgs.xvfb-run
    pkgs.xorg-server
    pkgs.xdotool
    pkgs.xprop
    pkgs.xwininfo
    pkgs.dbus
    pkgs.marco # the window manager of Sona's desktop
    pkgs.orca
    pkgs.at-spi2-core
    pkgs.gsettings-desktop-schemas
    pkgs.glib
    pkgs.xdg-utils
    pkgs.procps
  ];
  shellHook = ''
    export PYTHONPATH=${pkgs.speechd}/${pkgs.python3.sitePackages}''${PYTHONPATH:+:$PYTHONPATH}
    export XDG_DATA_DIRS=${pkgs.marco}/share/gsettings-schemas/${pkgs.marco.name}:${pkgs.gsettings-desktop-schemas}/share/gsettings-schemas/${pkgs.gsettings-desktop-schemas.name}:''${XDG_DATA_DIRS:-/usr/share}
    export DBUS_SESSION_CONF=${pkgs.dbus}/share/dbus-1/session.conf
    export ESPEAK_DATA=${pkgs.espeak-ng}/share/espeak-ng-data
  '';
}
