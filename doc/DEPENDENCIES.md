<!--
  SPDX-FileCopyrightText: 2026 Digsikah Contributors
  SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
  SPDX-License-Identifier: GPL-3.0-or-later
-->

# Dependencies

Users of the Windows installer or the portable version don't need any of
this: everything Digsikah needs comes with it. This page is for running
Digsikah from source and for building it.


## Runtime

### Required

 - [Python](https://www.python.org/) 3.11 or later
 - [GTK](https://gtk.org/) 4.20 or later
 - [PyGObject](https://pygobject.gnome.org/) 3.38 or later, the Python bindings for GTK

### Optional

 - [libadwaita](https://gitlab.gnome.org/GNOME/libadwaita) 1.6 or later.
   Digsikah looks the same without it; the Windows build doesn't include it.
 - [mutagen](https://mutagen.readthedocs.io/) 1.45 or later, to put covers
   inside songs. The Windows build includes it; without it, the option isn't
   shown.
 - [numpy](https://numpy.org/) and [soundfile](https://github.com/bastibe/python-soundfile),
   for the spectrogram of a song. On Windows they come with the FLAC Detective
   add-on, which also checks for fake FLAC files.


## Building

 - [setuptools](https://setuptools.pypa.io/), [build](https://build.pypa.io/)
   and [wheel](https://wheel.readthedocs.io/)
 - [gettext](https://www.gnu.org/software/gettext/), for the translations
 - On Windows: [cx_Freeze](https://cx-freeze.readthedocs.io/) for the program
   and [Inno Setup](https://jrsoftware.org/isinfo.php) for the installer. See
   `.github/workflows/digsikah-windows.yml` for every step.


## Testing

 - [pycodestyle](https://pycodestyle.pycqa.org/)
 - [pylint](https://pylint.readthedocs.io/)
 - Xvfb, on Linux, for the tests that open windows


## Installing

### Windows

In the UCRT64 shell of [MSYS2](https://www.msys2.org/):

```sh
python3 build-aux/windows/dependencies.py
```

### Linux

Your distribution needs GTK 4.20 or later. Where it has it:

 - Debian/Ubuntu:

   ```sh
   sudo apt install gir1.2-gtk-4.0 gir1.2-adw-1 python3-gi gettext python3-pycodestyle pylint
   ```

 - Fedora:

   ```sh
   sudo dnf install gtk4 libadwaita python3-gobject gettext python3-pycodestyle pylint
   ```

Where it doesn't, `build-aux/ci/test-env.nix` builds an environment with
[Nix](https://nixos.org/) that has everything, as the Linux test job does.
