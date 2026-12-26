#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Makes the FLAC Detective add-on for Digsikah.

Runs in MSYS2 (ucrt64) AFTER the program is frozen, so that none of this goes into the program itself. The result,
build/Digsikah-FLAC-Detective-<version>-x86_64.zip, has what pynicotine/sdaddons.py expects:

- addon.json
- site-packages/: FLAC Detective (PyPI, without its AI model and its own window) and what it needs
  (numpy, scipy, soundfile, mutagen, rich… from MSYS2)
- bin/: the DLLs all of them need, found by reading their import tables, and libsndfile-1.dll,
  which soundfile loads by name
- licenses/: THIRD-PARTY-NOTICES.txt and the license texts of the MSYS2 packages
  (made by third_party_notices.py --addon)"""

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

from importlib import metadata

CURRENT_PATH = os.path.dirname(os.path.realpath(__file__))
BUILD_PATH = os.path.join(CURRENT_PATH, "build")
STAGING_PATH = os.path.join(BUILD_PATH, "addon-flac-detective")
SITE_PATH = os.path.join(STAGING_PATH, "site-packages")
BIN_PATH = os.path.join(STAGING_PATH, "bin")
PREFIX_BIN_PATH = os.path.join(sys.prefix, "bin")

FLAC_DETECTIVE_VERSION = "2.6.1"
# Of its wheel on PyPI. pip refuses any other file, even with the same version number
FLAC_DETECTIVE_SHA256 = "6d72a384c90e6b6f6b1105c7ea36fe51a60eae55ff793d82a253964391ed15c8"
ADDON_ID = "flac_detective"
ASSET_NAME = "Digsikah-FLAC-Detective-{version}-x86_64.zip"  # the same as in pynicotine/sdaddons.py
EXTRA_DLLS = ["libsndfile-1.dll"]


def install_dependencies():

    prefix = os.environ.get("MINGW_PACKAGE_PREFIX", "mingw-w64-ucrt-x86_64")
    subprocess.check_call(["pacman", "--noconfirm", "-S", "--needed"] + [
        f"{prefix}-python-{name}" for name in ("pip", "mutagen", "numpy", "rich", "scipy", "soundfile")])

    # Hashes are only read from a file
    with tempfile.TemporaryDirectory() as folder_path:
        requirements_path = os.path.join(folder_path, "requirements.txt")

        with open(requirements_path, "w", encoding="utf-8") as requirements_file:
            requirements_file.write(
                f"flac-detective=={FLAC_DETECTIVE_VERSION} --hash=sha256:{FLAC_DETECTIVE_SHA256}\n")

        subprocess.check_call([sys.executable, "-m", "pip", "install", "--no-deps", "--no-cache-dir",
                               "--break-system-packages", "--require-hashes", "--only-binary", ":all:",
                               "-r", requirements_path])


def _requirement_name(requirement):

    name, _separator, marker = requirement.partition(";")

    if "extra" in marker:
        return None

    match = re.match(r"\s*([A-Za-z0-9._-]+)", name)
    return match.group(1) if match else None


def find_distributions(root_name):
    """flac-detective and everything it needs, as installed."""

    found = {}
    pending = [root_name]

    while pending:
        name = pending.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()

        if key in found:
            continue

        try:
            distribution = metadata.distribution(name)

        except metadata.PackageNotFoundError:
            print(f"Not installed, skipped: {name}")
            continue

        found[key] = distribution

        for requirement in distribution.requires or []:
            requirement_name = _requirement_name(requirement)

            if requirement_name:
                pending.append(requirement_name)

    return found


def copy_distribution(distribution):

    for file in distribution.files or []:
        relative_path = str(file)

        if relative_path.startswith("..") or "__pycache__" in relative_path:
            continue

        source_path = str(distribution.locate_file(file))

        if not os.path.isfile(source_path):
            continue

        target_path = os.path.join(SITE_PATH, relative_path)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        shutil.copy2(source_path, target_path)


def read_imported_dlls(file_path):
    """The DLL names in the import table of a Windows .dll/.pyd file."""

    with open(file_path, "rb") as file_handle:
        data = file_handle.read()

    if data[:2] != b"MZ":
        return []

    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]

    if data[pe_offset:pe_offset + 4] != b"PE\0\0":
        return []

    coff_offset = pe_offset + 4
    num_sections = struct.unpack_from("<H", data, coff_offset + 2)[0]
    optional_size = struct.unpack_from("<H", data, coff_offset + 16)[0]
    optional_offset = coff_offset + 20
    magic = struct.unpack_from("<H", data, optional_offset)[0]
    directories_offset = optional_offset + (112 if magic == 0x20B else 96)
    import_rva = struct.unpack_from("<I", data, directories_offset + 8)[0]

    sections = []
    section_offset = optional_offset + optional_size

    for index in range(num_sections):
        offset = section_offset + index * 40
        virtual_size, virtual_address, raw_size, raw_pointer = struct.unpack_from("<IIII", data, offset + 8)
        sections.append((virtual_address, max(virtual_size, raw_size), raw_pointer))

    def to_offset(rva):
        for virtual_address, size, raw_pointer in sections:
            if virtual_address <= rva < virtual_address + size:
                return rva - virtual_address + raw_pointer
        return None

    names = []
    descriptor_offset = to_offset(import_rva) if import_rva else None

    while descriptor_offset is not None:
        name_rva = struct.unpack_from("<I", data, descriptor_offset + 12)[0]

        if not name_rva:
            break

        name_offset = to_offset(name_rva)

        if name_offset is not None:
            names.append(data[name_offset:data.index(b"\0", name_offset)].decode("ascii", "replace"))

        descriptor_offset += 20

    return names


def copy_dlls():
    """Every DLL that the modules need and that MSYS2 has, except Python's own (the program already loaded it)."""

    os.makedirs(BIN_PATH, exist_ok=True)
    pending = list(EXTRA_DLLS)
    copied = set()

    for folder_path, _folders, file_names in os.walk(SITE_PATH):
        for file_name in file_names:
            if file_name.lower().endswith((".pyd", ".dll")):
                pending.extend(read_imported_dlls(os.path.join(folder_path, file_name)))

    while pending:
        dll_name = pending.pop()
        key = dll_name.lower()

        if key in copied or key.startswith("libpython"):
            continue

        source_path = os.path.join(PREFIX_BIN_PATH, dll_name)

        if not os.path.isfile(source_path):
            continue  # Windows' own

        copied.add(key)
        shutil.copy2(source_path, os.path.join(BIN_PATH, dll_name))
        pending.extend(read_imported_dlls(source_path))

    print(f"DLLs: {', '.join(sorted(copied))}")


def check_in_program(package_path):
    """The add-on runs with the standard library frozen in the program, not with this Python's: a module excluded in
    setup.py makes it fail there, and nobody sees it. So it checks a short FLAC here without the missing ones."""

    lib_path = os.path.join(package_path, "lib")

    with zipfile.ZipFile(os.path.join(lib_path, "library.zip")) as zip_file:
        available = {name.replace("\\", "/").split("/")[0].split(".")[0] for name in zip_file.namelist()}

    available.update(name.split(".")[0] for name in os.listdir(lib_path))
    available.update(sys.builtin_module_names)
    missing = sorted(name for name in sys.stdlib_module_names if name not in available)

    script = """
import os, sys, tempfile
missing, site_path = sys.argv[1].split(","), sys.argv[2]
for name in missing:
    if name not in sys.modules:
        sys.modules[name] = None
sys.path = [site_path] + [path for path in sys.path if "site-packages" not in path]
import numpy, soundfile
from flac_detective import FLACAnalyzer
with tempfile.TemporaryDirectory() as folder_path:
    file_path = os.path.join(folder_path, "noise.flac")
    noise = numpy.random.default_rng(0).normal(0, 0.1, (44100 * 5, 2))
    soundfile.write(file_path, noise, 44100, subtype="PCM_16")
    print("Verdict of FLAC Detective:", FLACAnalyzer().analyze_file(file_path)["verdict"])
"""
    subprocess.check_call([sys.executable, "-B", "-c", script, ",".join(missing), SITE_PATH])


def main():

    sys.path.insert(0, os.path.normpath(os.path.join(CURRENT_PATH, "..", "..")))
    import pynicotine  # pylint: disable=import-outside-toplevel

    install_dependencies()
    shutil.rmtree(STAGING_PATH, ignore_errors=True)
    os.makedirs(SITE_PATH)

    distributions = find_distributions("flac-detective")
    print(f"Modules: {', '.join(sorted(distributions))}")

    for distribution in distributions.values():
        copy_distribution(distribution)

    # Without its AI model (it would need PyTorch) and its own window (PySide6)
    for folder_name in ("models", "gui"):
        shutil.rmtree(os.path.join(SITE_PATH, "flac_detective", folder_name), ignore_errors=True)

    for module in ("flac_detective", "numpy", "scipy", "soundfile", "mutagen"):
        if not any(os.path.exists(os.path.join(SITE_PATH, module + suffix)) for suffix in ("", ".py")):
            raise RuntimeError(f"{module} is missing from the add-on")

    package_path = os.path.join(BUILD_PATH, "package", pynicotine.__application_name__)

    if not os.path.isdir(package_path):
        raise RuntimeError(f"The frozen program isn't in {package_path}: freeze it before making the add-on")

    check_in_program(package_path)
    copy_dlls()

    # The licenses travel with the add-on, as they do with the program
    subprocess.check_call([sys.executable, os.path.join(CURRENT_PATH, "third_party_notices.py"), "--addon",
                           STAGING_PATH])

    info = {
        "id": ADDON_ID,
        "version": pynicotine.__version__,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "platform": "win32",
        "flac_detective": FLAC_DETECTIVE_VERSION
    }

    with open(os.path.join(STAGING_PATH, "addon.json"), "w", encoding="utf-8") as info_file:
        json.dump(info, info_file, indent=2)

    zip_path = os.path.join(BUILD_PATH, ASSET_NAME.format(version=pynicotine.__version__))

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for folder_path, _folders, file_names in os.walk(STAGING_PATH):
            for file_name in file_names:
                file_path = os.path.join(folder_path, file_name)
                zip_file.write(file_path, os.path.relpath(file_path, STAGING_PATH).replace(os.sep, "/"))

    print(f"Add-on: {zip_path} ({os.path.getsize(zip_path) // (1024 * 1024)} MB)")

    # Its SHA-256 goes beside Digsikah.exe (before the installer and the portable zip are made), and the program only
    # installs this same zip (HASHES_FILE_NAME in pynicotine/sdaddons.py)
    with open(zip_path, "rb") as zip_file:
        zip_hash = hashlib.sha256(zip_file.read()).hexdigest()

    hashes_path = os.path.join(package_path, "addons.sha256.json")

    with open(hashes_path, "w", encoding="utf-8") as hashes_file:
        json.dump({ADDON_ID: zip_hash}, hashes_file, indent=2)

    print(f"SHA-256: {zip_hash} (in {hashes_path})")


if __name__ == "__main__":
    main()
