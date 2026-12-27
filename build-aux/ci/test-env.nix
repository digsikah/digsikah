# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# What the Linux job of tests.yml needs to run the tests that open windows. The GTK of Ubuntu is too old
# (4.14); this is GTK 4.24 + libadwaita, the same versions used for screenshots during development
let pkgs = import (fetchTarball "https://channels.nixos.org/nixpkgs-unstable/nixexprs.tar.xz") {}; in
pkgs.buildEnv {
  name = "digsikah-tests";
  ignoreCollisions = true;
  paths = with pkgs; [
    (python3.withPackages (p: [ p.pygobject3 p.mutagen p.pycodestyle p.pylint p.setuptools ]))
    gtk4 libadwaita glib.dev gsettings-desktop-schemas adwaita-icon-theme inter gettext dbus xvfb-run
  ];
}
