<!--
  SPDX-FileCopyrightText: 2026 Digsikah Contributors
  SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
  SPDX-License-Identifier: GPL-3.0-or-later
-->

# Development

How Digsikah is built, tested and released. Digsikah is a fork of
[Nicotine+](https://github.com/nicotine-plus/nicotine-plus): most of the
network and transfer code is theirs, and changes from Nicotine+ are merged in
regularly. Their own development guide is still worth reading for that part.


## Language and toolkit

 - Python 3.11 or later.
 - GTK 4.20 or later, through PyGObject. Digsikah's look relies on CSS
   variables and `@media`, which older GTK versions don't have.
 - libadwaita 1.6 or later is optional. The Windows build runs without it, so
   every screen must look right with and without it
   (`NICOTINE_LIBADWAITA=0` turns it off).

The full list is in [DEPENDENCIES.md](DEPENDENCIES.md).


## Running from source

### Windows

1. Install [MSYS2](https://www.msys2.org/) and open the **UCRT64** shell.
2. Clone the repository and go into it.
3. Install the same packages the Windows build uses:

   ```sh
   python3 build-aux/windows/dependencies.py
   ```

4. Start Digsikah:

   ```sh
   python3 nicotine
   ```

### Linux

Your distribution needs GTK 4.20 or later (Ubuntu 24.04 has 4.14). If it
doesn't have it, the Linux test job uses a [Nix](https://nixos.org/) environment with a recent GTK
and libadwaita, which also works for running the program:

```sh
nix-build build-aux/ci/test-env.nix -o env
```

See `.github/workflows/tests.yml` for the variables it sets.


## Tests

```sh
python3 -m unittest
```

Some tests open real windows and measure them (layout, type ramp,
accessibility). They need a screen; on Linux, run them under Xvfb:

```sh
xvfb-run --auto-servernum --server-args="-screen 0 1920x1080x24 -noreset" python3 -m unittest
```

The Windows job on GitHub skips those; the Linux job runs everything.

Style and obvious errors are checked with pycodestyle (120 columns) and a
narrow set of pylint checks. The exact command is in
`.github/workflows/tests.yml`.


## Code conventions

 - New modules written for Digsikah start with `sd` (`sdwishes.py`,
   `gtkgui/sdchat.py`) and carry the `Digsikah Contributors` copyright line.
   Files inherited from Nicotine+ keep theirs, with ours added when we change
   them (the GPL asks for it, and `test_sdlegal` checks it).
 - Some internal names still say `souldigger`, the program's earlier name: the
   `souldigger` section of the config file, `souldigger.db`,
   `style_souldigger.css` and the `SOULDIGGER_*` environment variables. They
   are never shown to users and stay as they are, so existing settings keep
   working.
 - Comments explain why the code does what it does, in English. What changed
   and when belongs in the commit message.
 - The same piece (a box, a header, a row, an empty screen) looks and behaves
   the same in every section. Reuse what exists before adding a new one.


## Translations

Digsikah is offered only in languages that are fully translated: Catalan,
Spanish, French, German, Italian, Basque and English. Every new text must be
translated into all of them, and `po/en.po` adapts English texts to sentence
case where needed. `test_i18n` fails on any missing or fuzzy entry, and on any
text that names Nicotine+ or the old name.

The other `.po` files come from Nicotine+ and are kept for future languages.
Edit `.po` files by hand, adding new entries at the end: tools that rewrap the
whole file make every merge from Nicotine+ conflict.


## Releases

The default branch, `main`, only moves when a version is published.

Versions follow `A.B.C`, with `a`, `b` or `rc` and a number for test versions
(`0.1.0b1`). Pushing a tag such as `v0.1.0b1` runs the *Digsikah for Windows*
workflow, which builds the installer, the portable `.zip` and the FLAC
Detective add-on, and creates the GitHub release with them. Test versions are
published as pre-releases.
