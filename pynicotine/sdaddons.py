# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: add-ons (D-366, D-367, D-399).

Only our own add-ons, checked and translated: none of the plugins of Nicotine+,
and nothing made by others. The first one is FLAC Detective, the checker of fake
FLACs (D-220): with it the Windows program went from 38 MB to 86 MB, so it's
optional.

An add-on is a .zip made by the same build as the program
(build-aux/windows/addon.py), with:

- addon.json: {"id": ..., "version": <Digsikah version>, "python": "3.12", "platform": "win32"}
- site-packages/: the Python modules
- bin/: the libraries (DLLs) they need

It's installed in <data folder>/addons/<id>/. When the program starts, the
folders are added to sys.path and to the places where Windows looks for DLLs.

Where it comes from (D-399): one click downloads it from the release of the same
version of Digsikah on GitHub, because its compiled parts only work with that
version. When Digsikah is updated, it's downloaded again on its own. It can
also be installed from a file (for tests, before there are releases).
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import zipfile

import pynicotine
from pynicotine.config import config
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.utils import encode_path

REPOSITORY = "digsikah/digsikah"
MAX_DOWNLOAD_SIZE = 200 * 1024 * 1024
MAX_UNCOMPRESSED_SIZE = 600 * 1024 * 1024

# Security review (D-619): the build writes, beside Digsikah.exe, the SHA-256 of each add-on it makes
# (build-aux/windows/addon.py). An add-on runs inside the program, so only the one made with this same
# build is installed: one that was changed on the way, or a zip someone sent you in a chat, is refused
HASHES_FILE_NAME = "addons.sha256.json"

STATE_NOT_INSTALLED = "not_installed"
STATE_INSTALLED = "installed"
STATE_OUTDATED = "outdated"      # made for another version of Digsikah: it's downloaded again
STATE_SYSTEM = "system"          # running from the source code, with the module installed in Python
STATE_WORKING = "working"        # downloading or installing


class AddonError(Exception):
    pass


class Addon:
    __slots__ = ("addon_id", "name", "module", "asset_name")

    def __init__(self, addon_id, name, module, asset_name):
        self.addon_id = addon_id
        self.name = name
        self.module = module
        self.asset_name = asset_name

    def get_asset_name(self, version=None):
        return self.asset_name.format(version=version or pynicotine.__version__)

    def get_download_url(self, version=None):

        version = version or pynicotine.__version__
        return (f"https://github.com/{REPOSITORY}/releases/download/v{version}/"
                f"{self.get_asset_name(version)}")


ADDONS = {
    "flac_detective": Addon("flac_detective", name="FLAC Detective", module="flac_detective",
                            asset_name="Digsikah-FLAC-Detective-{version}-x86_64.zip")
}


def python_version():
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def _is_safe_member(name):
    """No absolute paths and no «..»: everything stays inside the add-on's folder."""

    name = name.replace("\\", "/")

    if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        return False

    return ".." not in name.split("/")


def _read_info(zip_file):

    try:
        with zip_file.open("addon.json") as info_file:
            info = json.loads(info_file.read().decode("utf-8"))

    except (KeyError, ValueError) as error:
        raise AddonError(_("This file is not a Digsikah add-on")) from error

    if not isinstance(info, dict) or info.get("id") not in ADDONS:
        raise AddonError(_("This file is not a Digsikah add-on"))

    return info


def get_expected_hashes(folder_path=None):
    """{add-on id: SHA-256} of the add-ons made with this build, or {} when running from the source code."""

    if folder_path is None:
        if not getattr(sys, "frozen", False):
            return {}

        folder_path = os.path.dirname(sys.executable)

    try:
        with open(encode_path(os.path.join(folder_path, HASHES_FILE_NAME)), encoding="utf-8") as hashes_file:
            hashes = json.load(hashes_file)

    except (OSError, ValueError):
        return {}

    if not isinstance(hashes, dict):
        return {}

    return {addon_id: value.lower() for addon_id, value in hashes.items() if isinstance(value, str)}


def _get_file_hash(file_handle):

    digest = hashlib.sha256()

    for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
        digest.update(chunk)

    file_handle.seek(0)
    return digest.hexdigest()


def _open_addon_zip(file_path, stack):
    """The add-on's zip, and its SHA-256. What GitHub Actions gives you is a zip with the add-on's zip
    inside: that works too (the hash is then the inner zip's)."""

    with open(encode_path(file_path) if isinstance(file_path, str) else file_path, "rb") as outer_file:
        outer_hash = _get_file_hash(outer_file)

    zip_file = stack.enter(zipfile.ZipFile(file_path))
    names = zip_file.namelist()

    if "addon.json" in names:
        return zip_file, outer_hash

    inner_zips = [name for name in names if name.lower().endswith(".zip") and "/" not in name]

    if len(inner_zips) == 1:
        inner_file = stack.enter(zip_file.open(inner_zips[0]))
        inner_copy = stack.enter(tempfile.TemporaryFile())
        shutil.copyfileobj(inner_file, inner_copy)
        inner_copy.seek(0)
        inner_hash = _get_file_hash(inner_copy)
        inner_zip = stack.enter(zipfile.ZipFile(inner_copy))

        if "addon.json" in inner_zip.namelist():
            return inner_zip, inner_hash

    raise AddonError(_("This file is not a Digsikah add-on"))


class _Stack:
    """Closes what was opened, in reverse order."""

    def __init__(self):
        self.items = []

    def enter(self, item):
        self.items.append(item)
        return item

    def close(self):
        for item in reversed(self.items):
            try:
                item.close()
            except Exception:  # pylint: disable=broad-except
                pass


class Addons:
    __slots__ = ("folder_path", "hashes_folder_path", "_working", "_activated", "_dll_directories", "_last_error")

    def __init__(self, folder_path=None, hashes_folder_path=None):

        self.folder_path = folder_path or os.path.join(config.data_folder_path, "addons")
        self.hashes_folder_path = hashes_folder_path   # None: beside Digsikah.exe (tests give another one)
        self._working = set()
        self._activated = set()
        self._dll_directories = {}
        self._last_error = {}

        events.connect("start", self._start)

    # State #

    def get_addon_path(self, addon_id):
        return os.path.join(self.folder_path, addon_id)

    def get_info(self, addon_id):

        info_path = os.path.join(self.get_addon_path(addon_id), "addon.json")

        try:
            with open(encode_path(info_path), encoding="utf-8") as info_file:
                info = json.load(info_file)

        except (OSError, ValueError):
            return None

        return info if isinstance(info, dict) else None

    def is_in_system(self, addon_id):
        """Running from the source code with the module installed in Python (not the Windows program)."""

        if getattr(sys, "frozen", False) or addon_id in self._activated:
            return False

        import importlib.util  # pylint: disable=import-outside-toplevel

        try:
            return importlib.util.find_spec(ADDONS[addon_id].module) is not None

        except (ImportError, ValueError):
            return False

    def get_state(self, addon_id):

        if addon_id in self._working:
            return STATE_WORKING

        info = self.get_info(addon_id)

        if info is None:
            return STATE_SYSTEM if self.is_in_system(addon_id) else STATE_NOT_INSTALLED

        if info.get("version") != pynicotine.__version__ or info.get("python") != python_version():
            return STATE_OUTDATED

        return STATE_INSTALLED

    def get_last_error(self, addon_id):
        return self._last_error.get(addon_id)

    # Start #

    def _start(self):

        self._clean_up()

        for addon_id in ADDONS:
            info = self.get_info(addon_id)

            if info is None:
                continue

            if info.get("python") == python_version():
                self.activate(addon_id)

            if info.get("version") != pynicotine.__version__:
                # Digsikah was updated: the add-on of the new version, on its own (D-399)
                log.add(_("Digsikah was updated: downloading the add-on %s again"), ADDONS[addon_id].name)
                self.download(addon_id)

    def _clean_up(self):
        """What a removal or an update left behind, when Windows had its libraries in use."""

        try:
            with os.scandir(encode_path(self.folder_path)) as entries:
                for entry in entries:
                    name = entry.name.decode("utf-8", "replace") if isinstance(entry.name, bytes) else entry.name

                    if not entry.is_dir():
                        continue

                    if (name.startswith(".") or name.endswith(".old")
                            or not os.path.isfile(os.path.join(entry.path, b"addon.json" if isinstance(
                                entry.path, bytes) else "addon.json"))):
                        shutil.rmtree(entry.path, ignore_errors=True)

        except OSError:
            pass

    def activate(self, addon_id):
        """Its modules and libraries, available from now on."""

        addon_path = self.get_addon_path(addon_id)
        site_path = os.path.join(addon_path, "site-packages")
        bin_path = os.path.join(addon_path, "bin")

        if os.path.isdir(site_path) and site_path not in sys.path:
            sys.path.insert(0, site_path)

        if os.path.isdir(bin_path):
            paths = os.environ.get("PATH", "").split(os.pathsep)

            if bin_path not in paths:
                # soundfile looks for its library by name in PATH
                os.environ["PATH"] = os.pathsep.join([bin_path] + paths)

            if hasattr(os, "add_dll_directory") and addon_id not in self._dll_directories:
                try:
                    # Kept, to give the folder back at removal: while it's open Windows can't delete it
                    self._dll_directories[addon_id] = os.add_dll_directory(bin_path)
                except OSError:
                    pass

        import importlib  # pylint: disable=import-outside-toplevel
        importlib.invalidate_caches()
        self._activated.add(addon_id)

    def _release_dll_directory(self, addon_id):
        """Windows keeps the «bin» folder open while it's a DLL folder, and then it can't be moved or deleted."""

        dll_directory = self._dll_directories.pop(addon_id, None)

        if dll_directory is not None:
            dll_directory.close()

    # Install and remove #

    def install_from_file(self, file_path):
        """Raises AddonError with a text for the person when it can't."""

        stack = _Stack()

        try:
            zip_file, file_hash = _open_addon_zip(file_path, stack)
            info = _read_info(zip_file)
            addon_id = info["id"]
            expected_hash = get_expected_hashes(self.hashes_folder_path).get(addon_id)

            if not expected_hash and getattr(sys, "frozen", False):
                # Security review 19-12 (D-835): the installed program always has the file of hashes beside
                # Digsikah.exe. If it's missing (or doesn't name this add-on), nothing can be compared, and
                # any zip used to be installed. Now it's refused, as a changed one. From the source code
                # there's no build, so nothing is checked there (as before)
                log.add_debug("Add-on %s refused: no SHA-256 to compare with", addon_id)
                raise AddonError(_("This add-on wasn't made with this version of Digsikah, or it was changed "
                                   "on the way. Install it from Settings › Tools › Add-ons"))

            if expected_hash and file_hash != expected_hash:
                log.add_debug("Add-on %s refused: SHA-256 %s, expected %s", (addon_id, file_hash, expected_hash))
                raise AddonError(_("This add-on wasn't made with this version of Digsikah, or it was changed "
                                   "on the way. Install it from Settings › Tools › Add-ons"))

            if info.get("platform") and info["platform"] != sys.platform:
                raise AddonError(_("This add-on is for another system"))

            if info.get("python") != python_version():
                raise AddonError(_("This add-on is for another version of Digsikah. Download the one for "
                                   "version %s") % pynicotine.__version__)

            total_size = 0

            for member in zip_file.infolist():
                total_size += member.file_size

                if total_size > MAX_UNCOMPRESSED_SIZE or not _is_safe_member(member.filename):
                    raise AddonError(_("This file is not a Digsikah add-on"))

            os.makedirs(encode_path(self.folder_path), exist_ok=True)
            new_path = tempfile.mkdtemp(prefix=f".{addon_id}-", dir=self.folder_path)
            zip_file.extractall(new_path)

        except (OSError, zipfile.BadZipFile) as error:
            raise AddonError(_("This file is not a Digsikah add-on")) from error

        finally:
            stack.close()

        addon_path = self.get_addon_path(addon_id)
        old_path = None

        if os.path.isdir(addon_path):
            self._release_dll_directory(addon_id)
            old_path = addon_path + ".old"
            shutil.rmtree(old_path, ignore_errors=True)

            try:
                os.replace(addon_path, old_path)

            except OSError:
                # On Windows, a library already in use can't be moved: it's replaced at the next start
                old_path = None
                shutil.rmtree(addon_path, ignore_errors=True)

        os.replace(new_path, addon_path)

        if old_path is not None:
            shutil.rmtree(old_path, ignore_errors=True)

        self._last_error.pop(addon_id, None)
        self.activate(addon_id)
        log.add(_("Add-on installed: %s"), ADDONS[addon_id].name)
        events.emit("souldigger-addon-changed", addon_id)
        return addon_id

    def remove(self, addon_id):

        addon_path = self.get_addon_path(addon_id)
        self._release_dll_directory(addon_id)

        try:
            # Without the long-path prefix: rmtree joins names with os.sep, which is «/» in MSYS2's Python
            shutil.rmtree(encode_path(addon_path, prefix=False))

        except FileNotFoundError:
            pass

        except OSError:
            # Libraries in use on Windows: whatever is left goes at the next start
            pass

        site_path = os.path.join(addon_path, "site-packages")

        if site_path in sys.path:
            sys.path.remove(site_path)

        self._activated.discard(addon_id)
        events.emit("souldigger-addon-changed", addon_id)

    # Download #

    def download(self, addon_id, url=None):
        """In a thread of its own. When it ends: «souldigger-addon-changed»."""

        if addon_id in self._working:
            return

        self._working.add(addon_id)
        self._last_error.pop(addon_id, None)
        events.emit("souldigger-addon-changed", addon_id)

        url = url or ADDONS[addon_id].get_download_url()
        threading.Thread(target=self._download, args=(addon_id, url), name="DigsikahAddonDownload",
                         daemon=True).start()

    def _download(self, addon_id, url):

        from urllib.error import HTTPError  # pylint: disable=import-outside-toplevel
        from urllib.request import Request  # pylint: disable=import-outside-toplevel
        from urllib.request import urlopen  # pylint: disable=import-outside-toplevel

        error = None
        temp_path = None

        try:
            with urlopen(Request(url, headers={"User-Agent": "Digsikah"}), timeout=30) as response:
                with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as temp_file:
                    temp_path = temp_file.name
                    size = 0

                    while True:
                        chunk = response.read(1024 * 256)

                        if not chunk:
                            break

                        size += len(chunk)

                        if size > MAX_DOWNLOAD_SIZE:
                            raise AddonError(_("This file is not a Digsikah add-on"))

                        temp_file.write(chunk)

        except HTTPError as http_error:
            if http_error.code == 404:
                error = _("There's no published version of Digsikah %s with this add-on yet. You can install it "
                          "from a file") % pynicotine.__version__
            else:
                error = _("We couldn't download it. Check your connection and try again later.")

        except AddonError as addon_error:
            error = str(addon_error)

        except Exception:  # pylint: disable=broad-except
            error = _("We couldn't download it. Check your connection and try again later.")

        events.invoke_main_thread(self._downloaded, addon_id, temp_path, error)

    def _downloaded(self, addon_id, temp_path, error):

        try:
            if error is None:
                self.install_from_file(temp_path)

        except AddonError as addon_error:
            error = str(addon_error)

        except OSError:
            error = _("We couldn't install it. Try again later.")

        finally:
            if temp_path:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

        self._working.discard(addon_id)

        if error is not None:
            self._last_error[addon_id] = error
            log.add(_("Couldn't install the add-on %(name)s: %(error)s"), {
                "name": ADDONS[addon_id].name, "error": error})

        events.emit("souldigger-addon-changed", addon_id)
