# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What Digsikah adds to the menu of its taskbar button (right-click), which Windows calls a jump list: "Quit
Digsikah". "Close window", which Windows puts there, only sends the window to the tray. Windows draws the menu, and
opens a program for each entry: it's Digsikah itself, with --quit (sdquit.py).

Windows keeps the list after the program ends, so it's removed on quitting: there would be nothing to quit."""

import os
import sys

from pynicotine.sdquit import ARGUMENT

ICONS_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "gtkgui", "icons", "taskbar")

CLSID_DESTINATION_LIST = "77f10cf0-3db5-4966-b520-b7c54fd35ed6"
CLSID_OBJECT_COLLECTION = "2d3468c1-36a7-43b6-ac24-d3f02fd9607a"
CLSID_SHELL_LINK = "00021401-0000-0000-c000-000000000046"
IID_DESTINATION_LIST = "6332debf-87b5-4670-90c0-5e57b408a49e"
IID_OBJECT_ARRAY = "92ca9dcd-5622-4bba-a805-5e9f541bd8c9"
IID_OBJECT_COLLECTION = "5632b1a4-e38a-400a-928a-d4cd63230295"
IID_SHELL_LINK = "000214f9-0000-0000-c000-000000000046"
IID_PROPERTY_STORE = "886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"
PROPERTY_TITLE = ("f29f85e0-4ff9-1068-ab91-08002b27b3d9", 2)

# Places in the table of functions of each interface (shobjidl_core.h, propsys.h). The first three are IUnknown's
QUERY_INTERFACE, RELEASE = 0, 2
LIST_BEGIN, LIST_ADD_TASKS, LIST_COMMIT, LIST_DELETE = 4, 7, 8, 10
COLLECTION_ADD = 5
LINK_SET_ARGUMENTS, LINK_SET_ICON, LINK_SET_PATH = 11, 17, 20
STORE_SET_VALUE, STORE_COMMIT = 6, 7


def is_available():
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def is_taskbar_light():

    import winreg  # pylint: disable=import-outside-toplevel,import-error

    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "SystemUsesLightTheme")[0])

    except OSError:
        return False


def get_icon_path():
    """Windows doesn't recolour these icons: white on the dark taskbar, black on the light one."""
    return os.path.join(ICONS_PATH, "quit-black.ico" if is_taskbar_light() else "quit-white.ico")


class Com:
    """The few calls to Windows' COM objects needed here. Everything opened is released at the end."""

    def __init__(self):

        import ctypes  # pylint: disable=import-outside-toplevel

        class Guid(ctypes.Structure):
            _fields_ = [("data", ctypes.c_ubyte * 16)]

        class PropertyKey(ctypes.Structure):
            _fields_ = [("format", Guid), ("id", ctypes.c_ulong)]

        class PropVariant(ctypes.Structure):
            _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("text", ctypes.c_wchar_p),
                        ("padding", ctypes.c_void_p)]

        self.ctypes = ctypes
        self.PropertyKey = PropertyKey  # pylint: disable=invalid-name
        self.PropVariant = PropVariant  # pylint: disable=invalid-name
        self._Guid = Guid               # pylint: disable=invalid-name
        self._objects = []

        # A copy of its own of the library: the types said here are only for here
        self._ole32 = ctypes.WinDLL("ole32")
        self._ole32.CoCreateInstance.restype = ctypes.HRESULT
        self._ole32.CoCreateInstance.argtypes = (
            ctypes.POINTER(Guid), ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Guid),
            ctypes.POINTER(ctypes.c_void_p))

        # COM must be ready on this (GTK's) thread; if it already is, this changes nothing
        self._ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED

    def guid(self, text):
        from uuid import UUID  # pylint: disable=import-outside-toplevel
        return self._Guid.from_buffer_copy(UUID(text).bytes_le)

    def call(self, pointer, index, *args, argtypes=()):
        """Raises OSError if Windows says no."""

        ctypes = self.ctypes
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(table[index])(pointer, *args)

    def create(self, class_id, interface_id):

        ctypes = self.ctypes
        pointer = ctypes.c_void_p()
        self._ole32.CoCreateInstance(
            ctypes.byref(self.guid(class_id)), None, 0x1,  # CLSCTX_INPROC_SERVER
            ctypes.byref(self.guid(interface_id)), ctypes.byref(pointer))
        self._objects.append(pointer)
        return pointer

    def get_object(self, pointer, index, interface_id, *args, argtypes=()):
        """For the functions that end with the interface wanted and where to leave it."""

        ctypes = self.ctypes
        result = ctypes.c_void_p()
        self.call(
            pointer, index, *args, ctypes.byref(self.guid(interface_id)), ctypes.byref(result),
            argtypes=(*argtypes, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)))
        self._objects.append(result)
        return result

    def release(self):

        ctypes = self.ctypes

        for pointer in reversed(self._objects):
            table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[RELEASE])(pointer)

        self._objects.clear()


def create_link(com, title, program, arguments, icon_path):

    ctypes = com.ctypes
    link = com.create(CLSID_SHELL_LINK, IID_SHELL_LINK)
    # Some builds of Python give the paths with "/", and Windows' shell wants its own
    com.call(link, LINK_SET_PATH, program.replace("/", "\\"), argtypes=(ctypes.c_wchar_p,))
    com.call(link, LINK_SET_ARGUMENTS, arguments, argtypes=(ctypes.c_wchar_p,))
    com.call(link, LINK_SET_ICON, icon_path.replace("/", "\\"), 0, argtypes=(ctypes.c_wchar_p, ctypes.c_int))

    store = com.get_object(link, QUERY_INTERFACE, IID_PROPERTY_STORE)
    format_id, property_id = PROPERTY_TITLE
    key = com.PropertyKey(com.guid(format_id), property_id)
    value = com.PropVariant(vt=31, text=title)  # VT_LPWSTR
    com.call(
        store, STORE_SET_VALUE, ctypes.byref(key), ctypes.byref(value), argtypes=(ctypes.c_void_p, ctypes.c_void_p))
    com.call(store, STORE_COMMIT)
    return link


def set_tasks(tasks):
    """tasks: (title, program, arguments, icon path) of each entry. Raises OSError if Windows says no."""

    com = Com()
    ctypes = com.ctypes

    try:
        destinations = com.create(CLSID_DESTINATION_LIST, IID_DESTINATION_LIST)
        slots = ctypes.c_uint()
        com.get_object(
            destinations, LIST_BEGIN, IID_OBJECT_ARRAY, ctypes.byref(slots), argtypes=(ctypes.POINTER(ctypes.c_uint),))
        collection = com.create(CLSID_OBJECT_COLLECTION, IID_OBJECT_COLLECTION)

        for task in tasks:
            com.call(collection, COLLECTION_ADD, create_link(com, *task), argtypes=(ctypes.c_void_p,))

        com.call(
            destinations, LIST_ADD_TASKS, com.get_object(collection, QUERY_INTERFACE, IID_OBJECT_ARRAY),
            argtypes=(ctypes.c_void_p,))
        com.call(destinations, LIST_COMMIT)

    finally:
        com.release()


def delete_tasks():

    com = Com()

    try:
        com.call(com.create(CLSID_DESTINATION_LIST, IID_DESTINATION_LIST), LIST_DELETE, None,
                 argtypes=(com.ctypes.c_wchar_p,))
    finally:
        com.release()


def add_quit():

    if not is_available():
        return

    try:
        set_tasks([(_("Quit Digsikah"), sys.executable, ARGUMENT, get_icon_path())])

    except OSError as error:
        from pynicotine.logfacility import log  # pylint: disable=import-outside-toplevel
        log.add_debug("Cannot add Quit to the menu of the taskbar: %s", error)


def remove_quit():

    if not is_available():
        return

    try:
        delete_tasks()

    except OSError:
        # It stays there and does nothing
        pass
