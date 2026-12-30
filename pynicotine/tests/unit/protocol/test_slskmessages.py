# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import zlib

from unittest import TestCase
from unittest.mock import patch

from pynicotine.slskmessages import MAX_RESPONSE_FILES
from pynicotine.slskmessages import MIN_EXPANSION_LIMIT
from pynicotine.slskmessages import ONLY_COUNT
from pynicotine.slskmessages import AckNotifyPrivileges
from pynicotine.slskmessages import AddRoomMember
from pynicotine.slskmessages import CancelRoomMembership
from pynicotine.slskmessages import CancelRoomOwnership
from pynicotine.slskmessages import ChangePassword
from pynicotine.slskmessages import FileSearch
from pynicotine.slskmessages import FileSearchResponse
from pynicotine.slskmessages import FolderContentsResponse
from pynicotine.slskmessages import GetPeerAddress
from pynicotine.slskmessages import GetUserStatus
from pynicotine.slskmessages import JoinGlobalRoom
from pynicotine.slskmessages import ListCounter
from pynicotine.slskmessages import JoinRoom
from pynicotine.slskmessages import LeaveGlobalRoom
from pynicotine.slskmessages import Login
from pynicotine.slskmessages import MessageParser
from pynicotine.slskmessages import NotifyPrivileges
from pynicotine.slskmessages import RemoveRoomMember
from pynicotine.slskmessages import RoomSomething
from pynicotine.slskmessages import RoomType
from pynicotine.slskmessages import SayChatroom
from pynicotine.slskmessages import SetStatus
from pynicotine.slskmessages import SetWaitPort
from pynicotine.slskmessages import SharedFileListCount
from pynicotine.slskmessages import SharedFileListResponse
from pynicotine.slskmessages import UnwatchUser
from pynicotine.slskmessages import WatchUser
from pynicotine.slskmessages import max_expanded_size
from pynicotine.slskmessages import pack_bool
from pynicotine.slskmessages import pack_int32
from pynicotine.slskmessages import pack_ip
from pynicotine.slskmessages import pack_uint8
from pynicotine.slskmessages import pack_uint32
from pynicotine.slskmessages import pack_uint64
from pynicotine.slskmessages import pack_string


class SlskMessageTest(TestCase):

    def test_pack_objects(self):
        # Act
        boolean_message = pack_bool(123)
        unsigned_int8_message = pack_uint8(123)
        unsigned_int32_message = pack_uint32(123)
        signed_int32_message = pack_int32(123)
        unsigned_int64_message = pack_uint64(123)
        str_message = pack_string("teststring")
        ip_message = pack_ip("1.2.3.4")

        # Assert
        self.assertEqual(boolean_message, b"\x01")
        self.assertEqual(unsigned_int8_message, b"\x7B")
        self.assertEqual(unsigned_int32_message, b"\x7B\x00\x00\x00")
        self.assertEqual(signed_int32_message, b"\x7B\x00\x00\x00")
        self.assertEqual(unsigned_int64_message, b"\x7B\x00\x00\x00\x00\x00\x00\x00")
        self.assertEqual(str_message, b"\n\x00\x00\x00teststring")
        self.assertEqual(ip_message, b"\x04\x03\x02\x01")


class LoginMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = Login(username="test", password="s33cr3t", major_version=157, minor_version=19)

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(
            message,
            bytearray(b"\x04\x00\x00\x00test\x07\x00\x00\x00s33cr3t\x9d\x00\x00\x00 "
                      b"\x00\x00\x00dbc93f24d8f3f109deed23c3e2f8b74c\x13\x00\x00\x00")
        )


class ChangePasswordMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = ChangePassword(password="s33cr3t")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x07\x00\x00\x00s33cr3t")


class SetWaitPortMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = SetWaitPort(port=1337)

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"9\x05\x00\x00")


class GetPeerAddressMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = GetPeerAddress(username="user1")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00user1")


class WatchUserMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = WatchUser(username="user2")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00user2")


class UnwatchUserMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = UnwatchUser(username="user3")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00user3")


class GetUserStatusMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = GetUserStatus(username="user4")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00user4")


class FileSearchTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = FileSearch(token=524700074, search_term="70 gwen auto")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\xaaIF\x1f\x0c\x00\x00\x0070 gwen auto")


class SetStatusMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = SetStatus(status=1)

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x01\x00\x00\x00")


class NotifyPrivilegesMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = NotifyPrivileges(token=123456, username="user5")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"@\xe2\x01\x00\x05\x00\x00\x00user5")


class AckNotifyPrivilegesMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = AckNotifyPrivileges(token=123456)

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"@\xe2\x01\x00")


class JoinGlobalRoomMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = JoinGlobalRoom()

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"")


class LeaveGlobalRoomMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = LeaveGlobalRoom()

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"")


class SayChatroomMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = SayChatroom(room_name="room1", message="Wassup?")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00room1\x07\x00\x00\x00Wassup?")


class JoinRoomMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = JoinRoom(room_name="room2", room_type=RoomType.PUBLIC)
        obj_private = JoinRoom(room_name="room2", room_type=RoomType.PRIVATE)

        # Act
        message = obj.pack()
        message_private = obj_private.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00room2\x00\x00\x00\x00")
        self.assertEqual(message_private, b"\x05\x00\x00\x00room2\x01\x00\x00\x00")


class AddRoomMemberMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = AddRoomMember(room_name="room3", username="admin")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00room3\x05\x00\x00\x00admin")


class CancelRoomMembershipMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = CancelRoomMembership(room_name="room4")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00room4")


class CancelRoomOwnershipMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = CancelRoomOwnership(room_name="room5")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00room5")


class RoomSomethingMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = RoomSomething(room_name="room6")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00room6")


class RemoveRoomMemberMessageTest(TestCase):

    def test_pack(self):
        # Arrange
        obj = RemoveRoomMember(room_name="room7", username="admin")

        # Act
        message = obj.pack()

        # Assert
        self.assertEqual(message, b"\x05\x00\x00\x00room7\x05\x00\x00\x00admin")

    def test_unpack(self):
        # Arrange
        message = b"\x05\x00\x00\x00room7\x05\x00\x00\x00admin"

        # Act
        parser = MessageParser(memoryview(message))
        obj = RemoveRoomMember.unpack(parser)

        # Assert
        self.assertEqual(obj.room_name, "room7")
        self.assertEqual(obj.username, "admin")


class CompressedMessageLimitsTest(TestCase):
    """A small compressed message that expands to gigabytes hung the program: anyone who gets one of our
    searches can answer it."""

    FILE = b"\x01" + pack_uint32(1) + b"a" + bytes(8) + pack_uint32(0) + pack_uint32(0)

    @staticmethod
    def _parse(msg_class, content, allowed_ids=None):
        return msg_class.unpack(
            MessageParser(memoryview(zlib.compress(content)), source="user", allowed_ids=allowed_ids))

    def _search_response(self, num_files):
        return (pack_string("user") + pack_uint32(7) + pack_uint32(num_files) + self.FILE * num_files
                + b"\x01" + pack_uint32(1) + pack_uint32(1) + pack_uint32(0))

    def _folder_response(self, num_files):
        return (pack_uint32(7) + pack_string("dir") + pack_uint32(1) + pack_string("dir")
                + pack_uint32(num_files) + self.FILE * num_files)

    def test_normal_responses(self):

        self.assertEqual(len(self._parse(FileSearchResponse, self._search_response(5000), {7}).public_files), 5000)

        folders = self._parse(FolderContentsResponse, self._folder_response(5000), {"userdir"}).folders
        self.assertEqual(len(folders[0][1]), 5000)

    def test_too_many_files(self):

        for msg_class, content, allowed_ids in (
            (FileSearchResponse, self._search_response(MAX_RESPONSE_FILES + 1), {7}),
            (FolderContentsResponse, self._folder_response(MAX_RESPONSE_FILES + 1), {"userdir"})
        ):
            with self.subTest(msg_class=msg_class.__name__), self.assertRaises(ValueError):
                self._parse(msg_class, content, allowed_ids)

    def test_expansion(self):

        # A real list, even a very repetitive one, stays far below the proportion
        self.assertEqual(max_expanded_size(100, 2 ** 31), MIN_EXPANSION_LIMIT)
        self.assertEqual(max_expanded_size(10 * 1024 ** 2, 2 ** 31), 2000 * 1024 ** 2)
        self.assertEqual(max_expanded_size(100 * 1024 ** 2, 2 ** 31), 2 ** 31)

        with self.assertRaises(ValueError):
            self._parse(SharedFileListResponse, bytes(MIN_EXPANSION_LIMIT + 1))


class ListCountTest(TestCase):
    """Only how many files someone shares, without keeping them in memory."""

    @staticmethod
    def _pack_folder(path, files):

        content = pack_string(path) + pack_uint32(len(files))

        for name, size, attributes in files:
            content += pack_uint8(1) + pack_string(name) + size + pack_string("") + pack_uint32(len(attributes))

            for attribute, value in attributes:
                content += pack_uint32(attribute) + pack_uint32(value)

        return content

    def _parse(self, content, is_count):

        allowed_ids = {"anna", (ONLY_COUNT, "anna")} if is_count else {"anna"}
        return SharedFileListResponse.unpack(
            MessageParser(memoryview(zlib.compress(content)), source="anna", allowed_ids=allowed_ids))

    def test_same_numbers_as_the_whole_list(self):

        public = [self._pack_folder(f"Music\\Àlbum {num}", [
            (f"{song:02d} - Cançó.flac", pack_uint64(1000 + song), [(1, 200), (4, 44100), (5, 16)][:song % 4])
            for song in range(12)]) for num in range(3000)]
        public.append(self._pack_folder("Odd", [
            ("big.iso", pack_uint32(5) + b"\xff" * 4, []), ("x" * 5000, pack_uint64(7), []),
            ("empty", pack_uint64(0), [])]))
        public.append(self._pack_folder("y" * 5000, [("song.mp3", pack_uint64(9), [])]))
        private = [self._pack_folder("Locked", [("song.mp3", pack_uint64(3), [])])]
        content = pack_uint32(len(public)) + b"".join(public)

        for end in (b"", pack_uint32(77), pack_uint32(77) + pack_uint32(1) + private[0]):
            for piece_size in (100, 1024 * 1024):
                with self.subTest(end=len(end), piece_size=piece_size), patch.object(
                        ListCounter, "PIECE_SIZE", piece_size):
                    whole = self._parse(content + end, is_count=False)
                    count = self._parse(content + end, is_count=True)

                    self.assertIsInstance(count, SharedFileListCount)
                    self.assertNotIsInstance(whole, SharedFileListCount)
                    self.assertEqual(count.public_folders + count.private_folders, [])
                    self.assertGreater(count.sd_num_files, 36000)

                    for name in ("sd_num_files", "sd_num_folders", "sd_shared_size", "unknown"):
                        self.assertEqual(getattr(count, name), getattr(whole, name), name)

    def test_empty_and_broken_lists(self):

        self.assertEqual(self._parse(pack_uint32(0), is_count=True).sd_num_files, 0)

        for content in (b"", pack_uint32(2), pack_uint32(1) + pack_string("Music") + pack_uint32(2 ** 32 - 1),
                        pack_uint32(1) + pack_uint32(2 ** 32 - 1) + b"a"):
            with self.subTest(content=content), self.assertRaises(ValueError):
                self._parse(content, is_count=True)

        with self.assertRaises(ValueError):
            SharedFileListResponse.unpack(MessageParser(
                memoryview(zlib.compress(pack_uint32(5))[:-6]), source="anna", allowed_ids={(ONLY_COUNT, "anna")}))
