# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Anyone can connect to us and say they have someone else's username. What only that person can see must
go to the address the server gives for them. The real network thread runs here against a small server:
the real user is at 127.0.0.1, and whoever pretends to be them at 127.0.0.2."""

import os
import selectors
import shutil
import socket
import struct
import tempfile
import time

from threading import Thread
from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch

from pynicotine import slskproto
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.slskmessages import Address
from pynicotine.slskmessages import FileTransferInit
from pynicotine.slskmessages import ServerConnect
from pynicotine.slskmessages import SharedFileListResponse

REAL_IP = "127.0.0.1"
OTHER_IP = "127.0.0.2"
USERNAME = "friend"
FILE_LIST = b"names of locked files"


def uint32(value):
    return struct.pack("<I", value)


def string(value):
    return uint32(len(value)) + value.encode("utf-8")


def packed_ip(address):
    return socket.inet_aton(address)[::-1]


def can_use_other_address():

    try:
        with socket.socket() as sock:
            sock.bind((OTHER_IP, 0))

    except OSError:
        return False

    return True


class FakeServer(Thread):
    """Logs us in, and says that everyone is at the same address."""

    def __init__(self, peer_port):

        super().__init__(daemon=True)

        self.listen_socket = socket.create_server((REAL_IP, 0))
        self.port = self.listen_socket.getsockname()[1]
        self.peer_port = peer_port
        self.indirect_tokens = []

    def run(self):

        conn, _addr = self.listen_socket.accept()
        data = b""

        with conn:
            while True:
                try:
                    received = conn.recv(65536)

                except OSError:
                    return

                if not received:
                    return

                data += received

                while len(data) >= 8:
                    size, code = struct.unpack_from("<II", data)

                    if len(data) < size + 4:
                        break

                    self.process(conn, code, data[8:size + 4])
                    data = data[size + 4:]

    def process(self, conn, code, body):

        response = None

        if code == 1:
            response = b"\x01" + string("") + packed_ip(REAL_IP) + string("") + b"\x00"

        elif code == 3:
            response = body + packed_ip(REAL_IP) + uint32(self.peer_port) + uint32(0) + b"\x00\x00"

        elif code == 18:
            self.indirect_tokens.append(struct.unpack_from("<I", body)[0])

        if response is not None:
            conn.sendall(uint32(len(response) + 4) + uint32(code) + response)


class PeerConnectionTestCase(TestCase):
    """The network thread, logged in to the small server, and a friend that listens for connections."""

    def setUp(self):

        self.data_folder_path = tempfile.mkdtemp()
        config.set_data_folder(self.data_folder_path)
        config.set_config_file(os.path.join(self.data_folder_path, "temp_config"))

        selector_patch = patch.object(slskproto, "DefaultSelector", selectors.SelectSelector)
        selector_patch.start()
        self.addCleanup(selector_patch.stop)

        self.friend_socket = socket.create_server((REAL_IP, 0))
        self.server = FakeServer(self.friend_socket.getsockname()[1])
        self.server.start()
        self.sockets = [self.friend_socket, self.server.listen_socket]

        with socket.create_server((REAL_IP, 0)) as sock:
            self.port = sock.getsockname()[1]

        core.init_components(enabled_components={"network_thread"})
        config.sections["server"]["upnp"] = False
        self.verified_only = True
        self.logged_in = False
        events.connect("server-login", self.on_login)
        events.connect("shared-file-list-request", self.on_file_list_request)

        core.start()
        events.emit("enable-message-queue")
        core.send_message_to_network_thread(ServerConnect(
            addr=Address(REAL_IP, self.server.port), username="me", password="x", listen_port=self.port,
            interface_address=REAL_IP))
        self.assertTrue(self.wait_until(lambda: self.logged_in))

    def tearDown(self):

        core.quit()
        time.sleep(0.3)
        events.process_thread_events()

        for sock in self.sockets:
            sock.close()

        shutil.rmtree(self.data_folder_path)

    def on_login(self, _msg):
        self.logged_in = True

    def on_file_list_request(self, msg):
        response = SharedFileListResponse(cached_response=FILE_LIST)
        response.verified_only = self.verified_only
        core.send_message_to_peer(msg.username, response)

    @staticmethod
    def wait_until(condition, timeout=5):

        end_time = time.monotonic() + timeout

        while time.monotonic() < end_time:
            events.process_thread_events()

            if condition():
                return True

            time.sleep(0.01)

        return False

    def ask_for_file_list(self, ip_address):

        sock = socket.create_connection((REAL_IP, self.port), source_address=(ip_address, 0))
        self.sockets.append(sock)

        peer_init = b"\x01" + string(USERNAME) + string("P") + uint32(0)
        sock.sendall(uint32(len(peer_init)) + peer_init + uint32(4) + uint32(4))
        return sock

    def receives_file_list(self, sock, timeout=5):

        sock.setblocking(False)
        received = bytearray()

        def has_list():
            try:
                received.extend(sock.recv(65536))
            except OSError:
                pass

            return FILE_LIST in received

        return self.wait_until(has_list, timeout)

    def accept_friend_connection(self):

        self.friend_socket.setblocking(False)
        accepted = []

        def accept():
            try:
                accepted.append(self.friend_socket.accept()[0])
            except OSError:
                return False

            return True

        self.assertTrue(self.wait_until(accept))
        self.sockets.append(accepted[0])
        return accepted[0]


@skipIf(not can_use_other_address(), "needs a second local address")
class UsernameSpoofingTest(PeerConnectionTestCase):

    def test_other_address_gets_nothing(self):
        """The list goes to the real user, not to whoever asked for it with their username."""

        other = self.ask_for_file_list(OTHER_IP)
        friend = self.accept_friend_connection()

        self.assertTrue(self.receives_file_list(friend))
        self.assertFalse(self.receives_file_list(other, timeout=0.5))

    def test_connecting_again_gets_nothing(self):
        """Nor by connecting again while we look for the real user."""

        others = [self.ask_for_file_list(OTHER_IP) for _ in range(5)]
        friend = self.accept_friend_connection()

        self.assertTrue(self.receives_file_list(friend))

        for other in others:
            self.assertFalse(self.receives_file_list(other, timeout=0.2))

    def test_real_user_gets_list_on_same_connection(self):

        friend = self.ask_for_file_list(REAL_IP)
        self.assertTrue(self.receives_file_list(friend))

    def test_public_list_needs_no_verification(self):

        self.verified_only = False
        other = self.ask_for_file_list(OTHER_IP)
        self.assertTrue(self.receives_file_list(other))

    def test_indirect_tokens_are_not_consecutive(self):
        """Whoever guesses the token takes the place of the user we want to send a file to."""

        for number in range(4):
            core.send_message_to_peer(f"user{number}", FileTransferInit(number))

        tokens = self.server.indirect_tokens
        self.assertTrue(self.wait_until(lambda: len(tokens) == 4))
        self.assertFalse(any(abs(after - before) < 1000 for before, after in zip(tokens, tokens[1:])))

    def test_connections_per_address(self):

        # pylint: disable=protected-access

        limit = slskproto.NetworkThread.MAX_INCOMING_CONNS_PER_ADDRESS
        self.assertLess(limit, slskproto.NetworkThread.MAX_SOCKETS // 2)

        thread = next(callback.__self__ for callback in events._callbacks["queue-network-message"])

        for _ in range(limit):
            self.sockets.append(socket.create_connection((REAL_IP, self.port), source_address=(OTHER_IP, 0)))

        def count():
            return sum(1 for conn in list(thread._conns.values()) if conn.addr.ip == OTHER_IP)

        self.assertTrue(self.wait_until(lambda: count() == limit))

        # An address of the local network has no limit; one from outside does
        self.assertFalse(thread._is_address_limit_reached(OTHER_IP))

        with patch.object(slskproto, "IPv4Address") as address:
            address.return_value.is_private = False
            self.assertTrue(thread._is_address_limit_reached(OTHER_IP))
            self.assertFalse(thread._is_address_limit_reached("203.0.113.5"))
