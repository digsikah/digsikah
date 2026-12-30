# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Two Digsikah behind the same router: each one needs its own port."""

import re
import socket

from http.server import BaseHTTPRequestHandler
from http.server import HTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdport
from pynicotine.config import config
from pynicotine.portmapper import NATPMP
from pynicotine.portmapper import PortMapper
from pynicotine.portmapper import PortTakenError
from pynicotine.portmapper import UPnP
from pynicotine.slskproto import NetworkThread

# pylint: disable=protected-access

SERVICE_TYPE = "urn:schemas-upnp-org:service:WANIPConnection:1"
HOST = "127.0.0.1"
OTHER_HOST = "127.0.0.2"


class Router(BaseHTTPRequestHandler):
    """Like a real one: it lets anyone take a port away from another computer."""

    def do_POST(self):  # pylint: disable=invalid-name

        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        port = int(re.search("<NewExternalPort>(.*?)<", body).group(1))
        mappings = self.server.mappings
        status, answer = 200, ""

        if "#AddPortMapping" in self.headers["SOAPACTION"]:
            mappings[port] = (re.search("<NewInternalClient>(.*?)<", body).group(1), port)

        elif "#DeletePortMapping" in self.headers["SOAPACTION"]:
            mappings.pop(port, None)

        elif port in mappings:
            client, client_port = mappings[port]
            answer = (f"<NewInternalClient>{client}</NewInternalClient>"
                      f"<NewInternalPort>{client_port}</NewInternalPort>")
        else:
            status = 500

        self.send_response(status)
        self.end_headers()
        self.wfile.write(('<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
                          f"{answer}</s:Body></s:Envelope>").encode())

    def log_message(self, *_args):  # pylint: disable=arguments-differ
        pass


class PortAtHomeTest(TestCase):

    def setUp(self):

        self.router = HTTPServer((HOST, 0), Router)
        self.router.mappings = {}
        Thread(target=self.router.serve_forever, daemon=True).start()
        self.addCleanup(self.router.server_close)
        self.addCleanup(self.router.shutdown)

        # The other computer, listening
        self.other = socket.create_server((HOST, 0))
        self.addCleanup(self.other.close)
        self.port = self.other.getsockname()[1]

        service = UPnP.Service(SERVICE_TYPE, f"http://{HOST}:{self.router.server_port}/")
        self.natpmp_patcher = patch.object(NATPMP, "add_port_mapping", side_effect=OSError)
        find_service = patch.object(UPnP, "_find_service", return_value=service)
        upnp = patch.dict(config.sections["server"], {"upnp": True})

        for patcher in (self.natpmp_patcher, find_service, upnp):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.mapper = PortMapper()

    def _add(self, address):
        self.mapper.set_port(self.port, address)
        return self.mapper._add_port_mapping()

    def test_free_port(self):
        self.assertTrue(self._add(HOST))
        self.assertEqual(self.router.mappings, {self.port: (HOST, self.port)})

    def test_port_of_another_computer(self):
        """It's not taken away from them, and it isn't closed when we leave."""

        self.router.mappings[self.port] = (HOST, self.port)

        self.assertFalse(self._add(OTHER_HOST))
        self.mapper.remove_port_mapping(blocking=True)
        self.assertEqual(self.router.mappings, {self.port: (HOST, self.port)})

    def test_forgotten_entry(self):
        """Left behind by a computer that no longer listens: the port is ours."""

        self.router.mappings[self.port] = (HOST, self.port)
        self.other.close()

        self.assertTrue(self._add(OTHER_HOST))
        self.assertEqual(self.router.mappings, {self.port: (OTHER_HOST, self.port)})

    def test_taken_in_the_meantime(self):
        """Another program took our entry: leaving doesn't close theirs."""

        self.assertTrue(self._add(OTHER_HOST))
        self.router.mappings[self.port] = (HOST, self.port)
        self.mapper.remove_port_mapping(blocking=True)
        self.assertEqual(self.router.mappings, {self.port: (HOST, self.port)})

    def test_strange_owner(self):
        """What the router says isn't trusted blindly."""

        for owner in (("", 0), ("example.org", 80), (HOST, 99999)):
            self.router.mappings[self.port] = owner
            self.assertTrue(self._add(OTHER_HOST))

    def test_natpmp_gives_another_port(self):

        self.natpmp_patcher.stop()
        natpmp = NATPMP()
        natpmp.set_port(2234, HOST)
        response = Mock(result=0, public_port=40000)

        with (patch.object(NATPMP, "_get_gateway_address", return_value=HOST),
              patch.object(NATPMP, "_request_port_mapping", return_value=response) as request):
            with self.assertRaises(PortTakenError):
                natpmp.add_port_mapping(100)

            # What it gave us is returned
            self.assertEqual(request.call_args.kwargs["lease_duration"], 0)


class ListenPortTest(TestCase):

    def test_moves_to_the_next_port(self):

        thread = Mock(SD_PORT_ATTEMPTS=20, _listen_port=2234, _local_ip_address=HOST, _login_username="me",
                      _user_addresses={})
        thread._portmapper.add_port_mapping.side_effect = [False, False, True]

        with patch("pynicotine.slskproto.events") as events:
            NetworkThread._open_listen_port(thread)

        self.assertEqual(thread._listen_port, 2236)
        self.assertEqual(thread._user_addresses["me"].addr.port, 2236)
        events.emit_main_thread.assert_called_once_with("sd-listen-port", 2234, 2236, True)

    def test_a_router_that_never_gives_the_port(self):
        """Back to the chosen port, and nothing is saved."""

        thread = Mock(SD_PORT_ATTEMPTS=20, _listen_port=2234, _local_ip_address=HOST, _login_username="me",
                      _user_addresses={})
        thread._portmapper.add_port_mapping.return_value = False

        with patch("pynicotine.slskproto.events") as events:
            NetworkThread._open_listen_port(thread)

        self.assertEqual(thread._listen_port, 2234)
        self.assertEqual(thread._create_listen_socket.call_count, thread._close_listen_socket.call_count)
        events.emit_main_thread.assert_not_called()

    def test_keeps_the_new_port(self):

        state = dict(sdport._state)
        self.addCleanup(sdport._state.update, state)

        with (patch.dict(config.sections["server"], {"portrange": (2234, 2234)}),
              patch("pynicotine.config.Config.write_configuration") as write):
            sdport.on_listen_port(2234, 2235)
            self.assertEqual(sdport.get_problem(), ("moved", 2234, 2235))
            write.assert_not_called()

            sdport.on_listen_port(2234, 2235, True)
            self.assertEqual(sdport.get_problem(), ("taken", 2234, 2235))
            self.assertEqual(config.sections["server"]["portrange"], (2235, 2235))
            write.assert_called_once()
