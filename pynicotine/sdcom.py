# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Calling the objects of Windows (COM) with nothing but Python. Only for Windows."""


class ComCaller:

    # pylint: disable=invalid-name

    def __init__(self):

        import ctypes  # pylint: disable=import-outside-toplevel

        class Guid(ctypes.Structure):
            _fields_ = [("data", ctypes.c_ubyte * 16)]

        self.ctypes = ctypes
        self.Guid = Guid

    def guid(self, text):

        from uuid import UUID  # pylint: disable=import-outside-toplevel

        return self.Guid.from_buffer_copy(UUID(text).bytes_le)

    def call(self, pointer, index, *args, result=None):
        """The method of this index of a COM object or a voice. args: ctypes values, or references to them.
        result: ctypes type of what it returns, an HRESULT otherwise (which raises OSError if it's an error)."""

        ctypes = self.ctypes
        types = [ctypes.c_void_p if type(arg).__name__ == "CArgObject" or arg is None else type(arg) for arg in args]
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        function = ctypes.WINFUNCTYPE(result or ctypes.c_long, ctypes.c_void_p, *types)(table[index])
        value = function(pointer, *args)

        if result is None:
            self.check(value)

        return value

    @staticmethod
    def check(value):
        if value < 0:
            raise OSError(f"error 0x{value & 0xFFFFFFFF:08X}")

    def release(self, pointer):
        if pointer:
            self.call(pointer, 2, result=self.ctypes.c_ulong)
