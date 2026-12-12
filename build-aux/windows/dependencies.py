#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import subprocess
import sys

FLAC_DETECTIVE_VERSION = "2.6.1"


def install_pacman():
    """Install dependencies from the main MinGW repos."""

    arch = os.environ.get("ARCH", "x86_64")

    if arch == "arm64":
        prefix = "mingw-w64-clang-aarch64"
        mingw_type = "clangarm64"
    else:
        prefix = "mingw-w64-ucrt-x86_64"
        mingw_type = "ucrt64"

    packages = [f"{prefix}-ca-certificates",
                f"{prefix}-gettext-tools",
                f"{prefix}-gobject-introspection",
                f"{prefix}-gtk4",
                f"{prefix}-libadwaita",
                f"{prefix}-python-build",
                f"{prefix}-python-cx-freeze",
                f"{prefix}-python-gobject",
                f"{prefix}-python-pycodestyle",
                f"{prefix}-python-pylint",
                f"{prefix}-python-setuptools",
                f"{prefix}-python-wheel",
                f"{prefix}-webp-pixbuf-loader",
                # Souldigger: FLAC Detective, the checker of fake FLACs (D-220, D-365)
                f"{prefix}-python-mutagen",
                f"{prefix}-python-numpy",
                f"{prefix}-python-pip",
                f"{prefix}-python-rich",
                f"{prefix}-python-scipy",
                f"{prefix}-python-soundfile"]

    subprocess.check_call(["pacman", "--noconfirm", "-S", "--needed"] + packages)

    downgrade_packages = [f"{prefix}-python-cx-freeze-8.6.4-1-any.pkg.tar.zst",
                          f"{prefix}-python-freeze-core-0.6.1-1-any.pkg.tar.zst"]

    for package in downgrade_packages:
        subprocess.check_call(["curl", "-O", f"https://repo.msys2.org/mingw/{mingw_type}/{package}"])

    subprocess.check_call(["pacman", "--noconfirm", "-U"] + downgrade_packages)


def install_flac_detective():
    """Souldigger (D-365): FLAC Detective from PyPI, its dependencies from MSYS2 above. Without its optional
    AI model (16 MB, and it would need PyTorch) and without its own window (PySide6)."""

    import shutil  # pylint: disable=import-outside-toplevel

    subprocess.check_call([sys.executable, "-m", "pip", "install", "--no-deps", "--no-cache-dir",
                           "--break-system-packages", f"flac-detective=={FLAC_DETECTIVE_VERSION}"])

    import flac_detective  # pylint: disable=import-outside-toplevel,import-error

    package_path = os.path.dirname(flac_detective.__file__)

    for folder_name in ("models", "gui"):
        folder_path = os.path.join(package_path, folder_name)

        if os.path.isdir(folder_path):
            shutil.rmtree(folder_path)


if __name__ == "__main__":
    install_pacman()
    install_flac_detective()
