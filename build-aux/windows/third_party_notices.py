#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger (D-575): THIRD-PARTY-NOTICES.txt for the Windows build.

Runs in the MSYS2 shell after setup.py has frozen the program. It looks at every library (.dll, .pyd, .exe)
inside the frozen folder, asks pacman which MSYS2 package it comes from, and writes, for each package, its
version, license, website and where its source code is (the LGPL asks for it). The license files that MSYS2
keeps for each package are copied too. The result goes to the «licenses» folder next to Souldigger.exe,
where Settings › About › Third-party licenses finds it (pynicotine/sdlegal.py).

    python3 build-aux/windows/third_party_notices.py [frozen folder]

With --addon, the same for an add-on's folder (build-aux/windows/addon.py): its own header, and without
Python and cx_Freeze, which come with the program.

    python3 build-aux/windows/third_party_notices.py --addon <add-on folder>
"""

import os
import shutil
import subprocess
import sys

CURRENT_PATH = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PACKAGE_PATH = os.path.join(CURRENT_PATH, "build", "package", "Souldigger")
LIBRARY_EXTENSIONS = (".dll", ".pyd", ".exe")
# Inside the program although no file of theirs is a library of their own: Python's code is zipped, and
# Souldigger.exe itself is cx_Freeze's starter
ALWAYS_INCLUDED = ("python", "python-gobject", "python-cx-freeze")
SOURCES_URL = "https://repo.msys2.org/mingw/sources/"
PACKAGE_URL = "https://packages.msys2.org/base/"
SOURCE_CODE_FILE = "SOURCE-CODE.txt"  # the same as in pynicotine/sdlegal.py
# Packages that the build makes itself instead of taking them as MSYS2 publishes them. The LGPL asks to say
# what was changed and how to build it again
CHANGED_PACKAGES = {
    "gtk4": ("built by Souldigger from this same source with AccessKit turned on (-Daccesskit=enabled), so "
             "that screen readers can read the program. How: build-aux/windows/build-gtk-accesskit.sh, in "
             "Souldigger's source code")
}


def run(arguments):
    return subprocess.run(arguments, check=False, capture_output=True, text=True, encoding="utf-8",
                          errors="replace").stdout


def parse_file_list(output):
    """`pacman -Ql`: «package /path» lines → {file name in lower case: package}."""

    owners = {}

    for line in output.splitlines():
        package, _separator, path = line.partition(" ")

        if path.lower().endswith(LIBRARY_EXTENSIONS):
            owners.setdefault(os.path.basename(path).lower(), package)

    return owners


def parse_info(output):
    """`pacman -Qi`: the «Key : value» lines of one package (values that go on in the next line are joined)."""

    info = {}
    key = None

    for line in output.splitlines():
        if not line.strip():
            continue

        if line[:1].isspace() and key is not None:
            info[key] += " " + line.strip()
            continue

        key, _separator, value = line.partition(":")
        key = key.strip()
        info[key] = value.strip()

    return info


def short_name(package, prefix):
    """mingw-w64-ucrt-x86_64-gtk4 → gtk4."""
    return package[len(prefix):] if package.startswith(prefix) else package


def base_name(package, prefix):
    """mingw-w64-ucrt-x86_64-gtk4 → mingw-w64-gtk4, the name of its source package in MSYS2."""
    return "mingw-w64-" + short_name(package, prefix)


def find_libraries(package_path):

    names = set()

    for _folder_path, _folders, file_names in os.walk(package_path):
        for file_name in file_names:
            if file_name.lower().endswith(LIBRARY_EXTENSIONS):
                names.add(file_name.lower())

    return names


def format_entry(package, info, prefix, changed=None):

    if changed is None:
        changed = CHANGED_PACKAGES

    name = short_name(package, prefix)
    version = info.get("Version", "?")
    base = info.get("Base") or base_name(package, prefix)
    lines = [
        f"{name} {version}",
        f"  License: {info.get('Licenses', '?')}",
        f"  Website: {info.get('URL', '?')}",
        f"  Source code: {SOURCES_URL}{base}-{version}.src.tar.zst",
        f"  Package: {PACKAGE_URL}{base}"
    ]

    if name in changed:
        lines.append(f"  Changed: {changed[name]}")

    return "\n".join(lines)


def get_source_url(environ=None, run_git=None):
    """Where the source code of this very build is (GPL section 6): the commit on GitHub. GitHub Actions tells
    it in GITHUB_SERVER_URL, GITHUB_REPOSITORY and GITHUB_SHA; elsewhere, git is asked. None if neither knows."""

    if environ is None:
        environ = os.environ

    if run_git is None:
        def run_git(arguments):
            return run(["git", "-C", os.path.join(CURRENT_PATH, "..", "..")] + arguments)

    commit = (environ.get("GITHUB_SHA") or run_git(["rev-parse", "HEAD"]) or "").strip().lower()

    if len(commit) != 40 or any(character not in "0123456789abcdef" for character in commit):
        return None

    server = environ.get("GITHUB_SERVER_URL") or "https://github.com"
    # The same repository as __website_url__ in pynicotine/__init__.py
    repository = environ.get("GITHUB_REPOSITORY") or "kenjii91/nicotine-plus"
    return f"{server}/{repository}/tree/{commit}"


def main():

    arguments = sys.argv[1:]
    is_addon = "--addon" in arguments
    arguments = [argument for argument in arguments if argument != "--addon"]
    package_path = arguments[0] if arguments else DEFAULT_PACKAGE_PATH
    msystem_prefix = os.environ.get("MINGW_PACKAGE_PREFIX", "mingw-w64-ucrt-x86_64") + "-"
    licenses_path = os.path.join(package_path, "licenses")
    os.makedirs(licenses_path, exist_ok=True)

    owners = parse_file_list(run(["pacman", "-Ql"]))
    packages = {owners[name] for name in find_libraries(package_path) if name in owners}

    if not is_addon:
        packages.update(msystem_prefix + name for name in ALWAYS_INCLUDED)

    source_url = get_source_url()

    entries = []

    for package in sorted(packages):
        info = parse_info(run(["pacman", "-Qi", package]))

        if not info.get("Version"):
            continue  # Not installed (one of ALWAYS_INCLUDED)

        entries.append(format_entry(package, info, msystem_prefix, changed={} if is_addon else None))

        # MSYS2 keeps some packages' license files in share/licenses/<name>
        source_folder = os.path.join(os.environ.get("MINGW_PREFIX", sys.prefix), "share", "licenses",
                                     short_name(package, msystem_prefix))

        if os.path.isdir(source_folder):
            target_folder = os.path.join(licenses_path, "packages", short_name(package, msystem_prefix))
            shutil.copytree(source_folder, target_folder, dirs_exist_ok=True)

    if not entries:
        print("No MSYS2 package found: THIRD-PARTY-NOTICES.txt can't be made", file=sys.stderr)
        return 1

    header = (
        "Souldigger for Windows: third-party libraries\n"
        "=============================================\n\n"
        "Souldigger is free software under the GNU GPL 3.0 or later (COPYING.txt). This build also contains\n"
        "the libraries below, from MSYS2, each under its own license. The texts of the licenses are in this\n"
        "folder and in «packages». The libraries under the LGPL are separate files in the «lib» folder, which\n"
        "you can replace with your own build. The source code of each one is at the address given.\n\n"
        "The icons, flags, tag reader and country data inside Souldigger are listed in\n"
        "Settings › About › Third-party licenses.\n"
    )

    if source_url:
        header += f"\nThe source code of this build of Souldigger: {source_url}\n"

    if is_addon:
        header = (
            "Souldigger add-on: third-party libraries\n"
            "========================================\n\n"
            "This add-on of Souldigger contains the Python modules in «site-packages», each with its license in\n"
            "its .dist-info folder, and the libraries below, from MSYS2, each under its own license. The texts of\n"
            "the licenses are in this folder and in «packages». The source code of each one is at the address\n"
            "given.\n"
        )

        if source_url:
            header += f"\nHow this add-on is made, in the source code of Souldigger: {source_url}\n"

    with open(os.path.join(licenses_path, "THIRD-PARTY-NOTICES.txt"), "w", encoding="utf-8", newline="\r\n") as file:
        file.write(header + "\n" + "\n\n".join(entries) + "\n")

    # Settings › About › Source code opens this address (pynicotine/sdlegal.py)
    if source_url and not is_addon:
        with open(os.path.join(licenses_path, SOURCE_CODE_FILE), "w", encoding="utf-8", newline="\r\n") as file:
            file.write(source_url + "\n")

    print(f"THIRD-PARTY-NOTICES.txt: {len(entries)} packages, source code: {source_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
