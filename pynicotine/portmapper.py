# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2025 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import re
import struct
import sys
import time

from socket import (
    AF_INET,
    IP_MULTICAST_IF,
    IP_MULTICAST_TTL,
    IPPROTO_IP,
    IPPROTO_UDP,
    SO_BROADCAST,
    SOCK_DGRAM,
    SOL_SOCKET,
    create_connection,
    inet_aton,
    inet_ntoa,
    socket
)
from threading import Thread
from urllib.parse import urlsplit

import pynicotine
from pynicotine.config import config
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.utils import execute_command


class PortmapError(Exception):
    pass


class PortTakenError(PortmapError):
    """The router already sends the port to another computer of the same network."""


class BaseImplementation:
    __slots__ = ("port", "local_ip_address")

    def __init__(self):
        self.port = None
        self.local_ip_address = None

    def set_port(self, port: int, local_ip_address) -> None:
        self.port = port
        self.local_ip_address = local_ip_address


class NATPMP(BaseImplementation):
    """Implementation of the NAT-PMP protocol.

    https://www.rfc-editor.org/rfc/rfc6886.
    """

    __slots__ = ("_gateway_address",)

    NAME = "NAT-PMP"
    REQUEST_PORT = 5351
    REQUEST_ATTEMPTS = 2  # spec says 9, but 2 should be enough
    REQUEST_INIT_TIMEOUT = 0.250  # seconds
    SUCCESS_RESULT = 0

    class PortmapResponse:
        __slots__ = ("message", "result", "public_port")

        def __init__(self, message: bytes):

            self.message = message
            (
                _version,
                _op_code,
                self.result,
                _sec_since_epoch,
                _private_port,
                self.public_port,
                _lease_duration
            ) = struct.unpack("!BBHIHHI", message)

        def __bytes__(self):
            return self.message

    class PortmapRequest:
        __slots__ = ("_public_port", "_private_port", "_lease_duration")

        RESERVED_VALUE = 0
        TCP_OP_CODE = 2
        VERSION = 0

        def __init__(self, public_port: int, private_port: int, lease_duration: int):

            self._public_port = public_port
            self._private_port = private_port
            self._lease_duration = lease_duration

        def sendto(self, sock: socket, ip_address: str, port: int, num_attempt: int) -> None:

            msg = bytes(self)
            sock.sendto(msg, (ip_address, port))

            log.add_debug(
                "NAT-PMP: Portmap request attempt %s of %s to gateway %s, port %s: %s",
                (num_attempt, NATPMP.REQUEST_ATTEMPTS, ip_address, port, msg)
            )

        def __bytes__(self):

            return struct.pack(
                "!BBHHHI",
                self.VERSION,
                self.TCP_OP_CODE,
                self.RESERVED_VALUE,
                self._private_port,
                self._public_port,
                self._lease_duration
            )

    def __init__(self):
        super().__init__()
        self._gateway_address = None

    @staticmethod
    def _get_gateway_address():

        if sys.platform == "linux":
            gateway_address = None

            with open("/proc/net/route", encoding="utf-8") as file_handle:
                next(file_handle)  # Skip header

                for line in file_handle:
                    routes = line.strip().split()
                    destination_address = inet_ntoa(struct.pack("<L", int(routes[1], 16)))

                    if destination_address != "0.0.0.0":
                        continue

                    gateway_address = inet_ntoa(struct.pack("<L", int(routes[2], 16)))
                    break

            return gateway_address

        if sys.platform.startswith("haiku"):
            gateway_address = None
            output = execute_command("route", returnoutput=True, hidden=True)

            for line in output.splitlines():
                columns = line.strip().split()

                if len(columns) < 5:
                    continue

                new_gateway_address = columns[2]
                flags = columns[3]

                # D = RTF_DEFAULT
                if flags[0:1] == b"D" and new_gateway_address != b"-":
                    gateway_address = new_gateway_address
                    break

            return gateway_address

        if sys.platform == "win32":
            gateway_pattern = re.compile(b".*?0.0.0.0 +0.0.0.0 +(.*?) +?[^\n]*\n")
        else:
            gateway_pattern = re.compile(b"(?:default|0\\.0\\.0\\.0|::/0)\\s+([\\w\\.:]+)\\s+.*UG")

        output = execute_command("netstat -rn", returnoutput=True, hidden=True)
        return gateway_pattern.search(output).group(1)

    def _request_port_mapping(self, public_port: int, private_port: int, lease_duration: int):

        with socket(family=AF_INET, type=SOCK_DGRAM, proto=IPPROTO_UDP) as sock:
            log.add_debug("NAT-PMP: Binding socket to local IP address %s", self.local_ip_address)

            sock.bind((self.local_ip_address, 0))
            request = self.PortmapRequest(public_port, private_port, lease_duration)
            timeout_seconds = self.REQUEST_INIT_TIMEOUT

            for i in range(1, self.REQUEST_ATTEMPTS + 1):
                sock.settimeout(timeout_seconds)
                request.sendto(sock, self._gateway_address, self.REQUEST_PORT, i)

                try:
                    return self.PortmapResponse(message=sock.recv(16))

                except TimeoutError:
                    timeout_seconds *= 2

        log.add_debug("NAT-PMP: Giving up, all %s portmap requests timed out", self.REQUEST_ATTEMPTS)

        return None

    def add_port_mapping(self, lease_duration: int) -> None:

        self._gateway_address = self._get_gateway_address()
        response = self._request_port_mapping(
            public_port=self.port,
            private_port=self.port,
            lease_duration=lease_duration
        )
        result = response.result if response is not None else None

        if result != self.SUCCESS_RESULT:
            raise PortmapError(f"NAT-PMP error code {result}")

        if response.public_port != self.port:
            # Another computer has the port, and the router gave us a different one, which nobody would know about
            self._request_port_mapping(public_port=0, private_port=self.port, lease_duration=0)
            raise PortTakenError(f"NAT-PMP: External port {self.port} belongs to another computer")

    def remove_port_mapping(self) -> None:

        response = self._request_port_mapping(
            public_port=0,
            private_port=self.port,
            lease_duration=0
        )
        result = response.result if response is not None else None
        self._gateway_address = None

        if result != self.SUCCESS_RESULT:
            raise PortmapError(f"NAT-PMP error code {result}")


class UPnP(BaseImplementation):
    """Implementation of the UPnP protocol."""

    __slots__ = ("_service",)

    NAME = "UPnP"
    USER_AGENT = (
        f"Python/{sys.version.split()[0]} "
        "UPnP/2.0 "
        f"{pynicotine.__application_name__}/{pynicotine.__version__}"
    )
    MULTICAST_HOST = "239.255.255.250"
    MULTICAST_PORT = 1900
    MULTICAST_TTL = 2         # Should default to 2 according to UPnP specification
    MX_RESPONSE_DELAY = 1     # At least 1 second is sufficient according to UPnP specification
    HTTP_REQUEST_TIMEOUT = 5
    OWNER_CONNECT_TIMEOUT = 1  # Another computer of the same network answers at once
    CONFLICT_ERROR_CODE = "718"  # ConflictInMappingEntry
    MAX_RESPONSE_SIZE = 1048576  # 1 MiB; a router answers with a few KB

    @staticmethod
    def get_plain_xml(response_body: bytes) -> str:
        """The answer of a router. Any device of the network can answer, and none needs to declare entities or
        attributes, which is what makes reading XML dangerous."""

        text = response_body.decode("utf-8", "replace")

        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ValueError("Unexpected declarations in response")

        return text

    class Service:
        __slots__ = ("service_type", "control_url")

        def __init__(self, service_type: str, control_url: str):
            self.service_type = service_type
            self.control_url = control_url

    class SSDPResponse:
        """Simple Service Discovery Protocol (SSDP) response."""

        __slots__ = ("message", "headers")

        def __init__(self, message: str):

            import email.parser

            self.message = message
            self.headers = list(email.parser.Parser().parsestr("\r\n".join(message.splitlines()[1:])).items())

        def __bytes__(self):
            return self.message.encode("utf-8")

    class SSDPRequest:
        """Simple Service Discovery Protocol (SSDP) request."""

        __slots__ = ("headers",)

        def __init__(self, search_target: str):

            self.headers = {
                "HOST": f"{UPnP.MULTICAST_HOST}:{UPnP.MULTICAST_PORT}",
                "ST": search_target,
                "MAN": '"ssdp:discover"',
                "MX": str(UPnP.MX_RESPONSE_DELAY),
                "USER-AGENT": UPnP.USER_AGENT
            }

        def sendto(self, sock: socket, ip_address: str, port: int) -> None:

            msg = bytes(self)
            sock.sendto(msg, (ip_address, port))

            log.add_debug("UPnP: SSDP request sent: %s", msg)

        def __bytes__(self):

            headers = ["M-SEARCH * HTTP/1.1"]

            for header_name, header_value in self.headers.items():
                headers.append(f"{header_name}: {header_value}")

            return "\r\n".join(headers).encode("utf-8") + b"\r\n\r\n"

    class SSDP:

        @staticmethod
        def get_service_control_url(location_url: str):

            service_type = None
            control_url = None

            try:
                from urllib.error import HTTPError
                from urllib.request import urlopen
                from xml.etree import ElementTree

                try:
                    with urlopen(location_url, timeout=UPnP.HTTP_REQUEST_TIMEOUT) as response:
                        response_body = response.read(UPnP.MAX_RESPONSE_SIZE)

                except HTTPError as error:
                    # Received HTTP error, check what the response body says
                    response_body = error.read(UPnP.MAX_RESPONSE_SIZE)

                log.add_debug("UPnP: Device description response from %s: %s", (location_url, response_body))

                xml = ElementTree.fromstring(UPnP.get_plain_xml(response_body))

                for service in xml.findall(".//{urn:schemas-upnp-org:device-1-0}service"):
                    found_service_type = service.find(".//{urn:schemas-upnp-org:device-1-0}serviceType").text

                    if found_service_type in {
                        "urn:schemas-upnp-org:service:WANIPConnection:2",
                        "urn:schemas-upnp-org:service:WANIPConnection:1",
                        "urn:schemas-upnp-org:service:WANPPPConnection:1"
                    }:
                        # We found a router with UPnP enabled
                        location_url_parts = urlsplit(location_url)
                        location_url_base = f"{location_url_parts.scheme}://{location_url_parts.netloc}/"
                        control_url = service.find(".//{urn:schemas-upnp-org:device-1-0}controlURL").text

                        # Relative URL
                        if control_url.startswith("/"):
                            control_url = location_url_base + control_url.lstrip("/")

                        # Absolute URL (allowed in UPnP 1.0)
                        elif not control_url.startswith(location_url_base):
                            log.add_debug(
                                "UPnP: Invalid control URL %s for service %s, ignoring",
                                (control_url, found_service_type)
                            )
                            control_url = None
                            continue

                        service_type = found_service_type
                        break

            except Exception as error:
                # Invalid response
                log.add_debug("UPnP: Invalid device description response from %s: %s", (location_url, error))

            return service_type, control_url

        @staticmethod
        def add_service(services: dict[str, UPnP.Service], locations, ssdp_response: UPnP.SSDPResponse) -> None:

            response_headers = {k.upper(): v for k, v in ssdp_response.headers}
            log.add_debug("UPnP: Device search response: %s", bytes(ssdp_response))

            if "LOCATION" not in response_headers:
                log.add_debug("UPnP: M-SEARCH response did not contain a LOCATION header: %s", ssdp_response.headers)
                return

            location = response_headers["LOCATION"]

            if location in locations:
                log.add_debug("UPnP: Device location was previously processed, ignoring")
                return

            locations.add(location)

            if urlsplit(location).scheme.lower() not in {"http", "https"}:
                log.add_debug("UPnP: Device location is not a web address, ignoring")
                return

            service_type, control_url = UPnP.SSDP.get_service_control_url(location)

            if service_type is None or control_url is None:
                log.add_debug("UPnP: No router with UPnP enabled in device search response, ignoring")
                return

            log.add_debug("UPnP: Device details: service_type '%s'; control_url '%s'", (service_type, control_url))

            if service_type in services:
                log.add_debug("UPnP: Service was previously added, ignoring")
                return

            services[service_type] = UPnP.Service(service_type=service_type, control_url=control_url)

            log.add_debug("UPnP: Added service to list")

        @staticmethod
        def get_services(private_ip) -> dict[str, UPnP.Service]:

            log.add_debug("UPnP: Discovering… delay=%s seconds", UPnP.MX_RESPONSE_DELAY)

            # Create a UDP socket and set its timeout
            with socket(family=AF_INET, type=SOCK_DGRAM, proto=IPPROTO_UDP) as sock:
                log.add_debug("UPnP: Binding socket to local IP address %s", private_ip)

                sock.setsockopt(IPPROTO_IP, IP_MULTICAST_IF, inet_aton(private_ip))
                sock.setsockopt(IPPROTO_IP, IP_MULTICAST_TTL, struct.pack("B", UPnP.MULTICAST_TTL))
                sock.setsockopt(SOL_SOCKET, SO_BROADCAST, 1)
                sock.settimeout(UPnP.MX_RESPONSE_DELAY + 0.1)  # Larger timeout in case data arrives at the last moment
                sock.bind((private_ip, 0))

                # Protocol 2
                wan_igd2 = UPnP.SSDPRequest("urn:schemas-upnp-org:device:InternetGatewayDevice:2")
                wan_ip2 = UPnP.SSDPRequest("urn:schemas-upnp-org:service:WANIPConnection:2")

                wan_igd2.sendto(sock, UPnP.MULTICAST_HOST, UPnP.MULTICAST_PORT)
                wan_ip2.sendto(sock, UPnP.MULTICAST_HOST, UPnP.MULTICAST_PORT)

                # Protocol 1
                wan_igd1 = UPnP.SSDPRequest("urn:schemas-upnp-org:device:InternetGatewayDevice:1")
                wan_ip1 = UPnP.SSDPRequest("urn:schemas-upnp-org:service:WANIPConnection:1")
                wan_ppp1 = UPnP.SSDPRequest("urn:schemas-upnp-org:service:WANPPPConnection:1")

                wan_igd1.sendto(sock, UPnP.MULTICAST_HOST, UPnP.MULTICAST_PORT)
                wan_ip1.sendto(sock, UPnP.MULTICAST_HOST, UPnP.MULTICAST_PORT)
                wan_ppp1.sendto(sock, UPnP.MULTICAST_HOST, UPnP.MULTICAST_PORT)

                locations = set()
                services = {}

                while True:
                    try:
                        message = sock.recv(65507)  # Maximum size of UDP message
                        UPnP.SSDP.add_service(
                            services, locations, UPnP.SSDPResponse(message.decode("utf-8", "replace")))

                    except TimeoutError:
                        break

                log.add_debug("UPnP: %s service(s) detected", len(services))

            return services

    def __init__(self):
        super().__init__()
        self._service = None

    @staticmethod
    def _find_service(private_ip):

        services = UPnP.SSDP.get_services(private_ip)
        service = services.get("urn:schemas-upnp-org:service:WANIPConnection:2")

        if not service:
            service = services.get("urn:schemas-upnp-org:service:WANIPConnection:1")

        if not service:
            service = services.get("urn:schemas-upnp-org:service:WANPPPConnection:1")

        return service

    def _request_port_mapping(
        self, public_port: int, private_ip, private_port: int, mapping_description, lease_duration: int
    ):
        """Function that adds a port mapping to the router.

        If a port mapping already exists, it is updated with a lease
        period of 12 hours.
        """

        from urllib.error import HTTPError
        from urllib.request import Request
        from urllib.request import urlopen
        from xml.etree import ElementTree

        service_type = self._service.service_type
        control_url = self._service.control_url

        log.add_debug("UPnP: Adding port mapping (%s %s, %s) at url '%s'",
                      (private_ip, private_port, service_type, control_url))

        headers = {
            "Host": urlsplit(control_url).netloc,
            "Content-Type": "text/xml; charset=utf-8",
            "USER-AGENT": self.USER_AGENT,
            "SOAPACTION": f'"{service_type}#AddPortMapping"'
        }

        body = (
            ('<?xml version="1.0"?>\r\n'
             + '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
             + 's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
             + "<s:Body>"
             + '<u:AddPortMapping xmlns:u="%s">'
             + "<NewRemoteHost></NewRemoteHost>"
             + "<NewExternalPort>%s</NewExternalPort>"
             + "<NewProtocol>TCP</NewProtocol>"
             + "<NewInternalPort>%s</NewInternalPort>"
             + "<NewInternalClient>%s</NewInternalClient>"
             + "<NewEnabled>1</NewEnabled>"
             + "<NewPortMappingDescription>%s</NewPortMappingDescription>"
             + "<NewLeaseDuration>%s</NewLeaseDuration>"
             + "</u:AddPortMapping>"
             + "</s:Body>"
             + "</s:Envelope>\r\n") %
            (service_type, public_port, private_port, private_ip, mapping_description, lease_duration)
        ).encode("utf-8")

        log.add_debug("UPnP: Add port mapping request headers: %s", headers)
        log.add_debug("UPnP: Add port mapping request contents: %s", body)

        try:
            request = Request(control_url, data=body, headers=headers)
            with urlopen(request, timeout=self.HTTP_REQUEST_TIMEOUT) as response:
                response_body = response.read(UPnP.MAX_RESPONSE_SIZE)

        except HTTPError as error:
            # Received HTTP error, but response might also contain UPnP error code.
            # E.g. MikroTik routers that send UPnP error 725 (OnlyPermanentLeasesSupported).
            response_body = error.read(UPnP.MAX_RESPONSE_SIZE)

        xml = ElementTree.fromstring(UPnP.get_plain_xml(response_body))

        if xml.find(".//{http://schemas.xmlsoap.org/soap/envelope/}Body") is None:
            raise PortmapError(f"Invalid response: {response_body}")

        log.add_debug("UPnP: Add port mapping response: %s", response_body)

        error_code = xml.findtext(".//{urn:schemas-upnp-org:control-1-0}errorCode")
        error_description = xml.findtext(".//{urn:schemas-upnp-org:control-1-0}errorDescription")

        return error_code, error_description

    def _find_port_owner(self) -> tuple[str, int] | None:
        """The computer (address, port) the router sends our port to. None if there isn't one, or if the router
        doesn't say it."""

        from urllib.request import Request
        from urllib.request import urlopen
        from xml.etree import ElementTree

        service_type = self._service.service_type
        control_url = self._service.control_url
        headers = {
            "Host": urlsplit(control_url).netloc,
            "Content-Type": "text/xml; charset=utf-8",
            "USER-AGENT": self.USER_AGENT,
            "SOAPACTION": f'"{service_type}#GetSpecificPortMappingEntry"'
        }
        body = (
            '<?xml version="1.0"?>\r\n'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            "<s:Body>"
            f'<u:GetSpecificPortMappingEntry xmlns:u="{service_type}">'
            "<NewRemoteHost></NewRemoteHost>"
            f"<NewExternalPort>{self.port}</NewExternalPort>"
            "<NewProtocol>TCP</NewProtocol>"
            "</u:GetSpecificPortMappingEntry>"
            "</s:Body>"
            "</s:Envelope>\r\n"
        ).encode("utf-8")

        try:
            with urlopen(Request(control_url, data=body, headers=headers),
                         timeout=self.HTTP_REQUEST_TIMEOUT) as response:
                xml = ElementTree.fromstring(self.get_plain_xml(response.read(self.MAX_RESPONSE_SIZE)))

            ip_address = (xml.findtext(".//NewInternalClient") or "").strip()
            inet_aton(ip_address)
            return ip_address, int(xml.findtext(".//NewInternalPort"))

        except Exception as error:
            # Usually error 714: nobody has the port
            log.add_debug("UPnP: No known owner of external port %s: %s", (self.port, error))
            return None

    def _is_port_taken(self) -> bool:
        """If another computer has the port and listens on it, taking it away would leave that computer without
        downloads, or us without ours. An entry left behind by a computer that isn't there any more doesn't count."""

        owner = self._find_port_owner()

        if owner is None or owner[0] == self.local_ip_address:
            return False

        try:
            with create_connection(owner, timeout=self.OWNER_CONNECT_TIMEOUT):
                return True

        except (OSError, OverflowError):
            return False

    def add_port_mapping(self, lease_duration: int, is_renewal: bool = False) -> None:
        """This function supports creating a Port Mapping via the UPnP IGDv1
        and IGDv2 protocol.

        Any UPnP port mapping done with IGDv2 will expire after a
        maximum of 7 days (lease period), according to the protocol. We
        set the lease period to a shorter 12 hours, and regularly renew
        the port mapping.
        """

        # Find router
        self._service = self._find_service(self.local_ip_address)

        if not self._service:
            raise PortmapError(_("No UPnP devices found"))

        if not is_renewal and self._is_port_taken():
            raise PortTakenError(f"UPnP: External port {self.port} belongs to another computer")

        # Perform the port mapping
        log.add_debug("UPnP: Trying to redirect external WAN port %s TCP => %s port %s TCP",
                      (self.port, self.local_ip_address, self.port))

        error_code, error_description = self._request_port_mapping(
            public_port=self.port,
            private_ip=self.local_ip_address,
            private_port=self.port,
            mapping_description="Digsikah",
            lease_duration=lease_duration
        )

        if error_code == "725" and lease_duration > 0:
            log.add_debug("UPnP: Router requested permanent lease duration")
            self.add_port_mapping(lease_duration=0, is_renewal=is_renewal)
            return

        if error_code == self.CONFLICT_ERROR_CODE:
            raise PortTakenError(f"UPnP: External port {self.port} belongs to another computer")

        if error_code or error_description:
            raise PortmapError(f"Error code {error_code}: {error_description}")

    def remove_port_mapping(self) -> None:

        if not self._service:
            return

        owner = self._find_port_owner()

        if owner is not None and owner[0] != self.local_ip_address:
            # Another computer took it in the meantime: it's not ours to close
            self._service = None
            return

        from urllib.error import HTTPError
        from urllib.request import Request
        from urllib.request import urlopen

        service_type = self._service.service_type
        control_url = self._service.control_url
        self._service = None

        headers = {
            "Host": urlsplit(control_url).netloc,
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPACTION": f'"{service_type}#DeletePortMapping"'
        }

        body = (
            ('<?xml version="1.0"?>\r\n'
             + '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
             + 's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
             + "<s:Body>"
             + '<u:DeletePortMapping xmlns:u="%s">'
             + "<NewRemoteHost></NewRemoteHost>"
             + "<NewExternalPort>%s</NewExternalPort>"
             + "<NewProtocol>TCP</NewProtocol>"
             + "</u:DeletePortMapping>"
             + "</s:Body>"
             + "</s:Envelope>\r\n") %
            (service_type, self.port)
        ).encode("utf-8")

        log.add_debug("UPnP: Remove port mapping request headers: %s", headers)
        log.add_debug("UPnP: Remove port mapping request contents: %s", body)

        try:
            request = Request(control_url, data=body, headers=headers)
            with urlopen(request, timeout=self.HTTP_REQUEST_TIMEOUT) as response:
                response_body = response.read(UPnP.MAX_RESPONSE_SIZE)

        except HTTPError as error:
            # Received HTTP error, but response body might contain useful information
            response_body = error.read(UPnP.MAX_RESPONSE_SIZE)

        log.add_debug("UPnP: Remove port mapping response: %s", response_body)


class PortMapper:
    """Class that handles Port Mapping."""

    __slots__ = ("_active_implementation", "_has_port", "_is_mapping_port", "_timer",
                 "_natpmp", "_upnp")

    RENEWAL_INTERVAL = 7200   # 2 hours
    LEASE_DURATION = 43200    # 12 hours

    def __init__(self):

        self._active_implementation = None
        self._has_port = False
        self._is_mapping_port = False
        self._timer = None
        self._natpmp = NATPMP()
        self._upnp = UPnP()

    def _wait_until_ready(self) -> None:

        while self._is_mapping_port:
            # Port mapping in progress, wait until it's finished
            time.sleep(0.1)

    def _add_port_mapping(self) -> bool:
        """Returns False if the port belongs to another computer of the network, and True otherwise."""

        self._wait_until_ready()

        if not config.sections["server"]["upnp"]:
            return True

        is_renewal = self._active_implementation is not None
        self._is_mapping_port = True
        log.add_debug("Creating Port Mapping rule…")

        try:
            self._active_implementation = self._natpmp
            self._natpmp.add_port_mapping(self.LEASE_DURATION)

        except PortTakenError as error:
            return self._leave_taken_port(error)

        except Exception as natpmp_error:
            log.add_debug("NAT-PMP not available, falling back to UPnP: %s", natpmp_error)

            try:
                self._active_implementation = self._upnp
                self._upnp.add_port_mapping(self.LEASE_DURATION, is_renewal)

            except PortTakenError as error:
                return self._leave_taken_port(error)

            except Exception as upnp_error:
                log.add(_("%(protocol)s: Failed to forward external port %(external_port)s: %(error)s"), {
                    "protocol": self._active_implementation.NAME,
                    "external_port": self._active_implementation.port,
                    "error": upnp_error
                })

                if str(upnp_error) != _("No UPnP devices found"):
                    from traceback import format_exc
                    log.add_debug(format_exc())

                self._active_implementation = None
                self._is_mapping_port = False
                return True

        log.add(_("%(protocol)s: External port %(external_port)s successfully forwarded to local "
                  "IP address %(ip_address)s port %(local_port)s"), {
            "protocol": self._active_implementation.NAME,
            "external_port": self._active_implementation.port,
            "ip_address": self._active_implementation.local_ip_address,
            "local_port": self._active_implementation.port
        })
        self._is_mapping_port = False
        return True

    def _leave_taken_port(self, error: PortTakenError) -> bool:

        log.add_debug("Port not forwarded: %s", error)

        self._active_implementation = None
        self._is_mapping_port = False
        return False

    def _remove_port_mapping(self) -> None:

        self._wait_until_ready()

        if not self._active_implementation:
            return

        self._is_mapping_port = True

        try:
            self._active_implementation.remove_port_mapping()

        except Exception as error:
            log.add_debug("%s: Failed to remove port mapping: %s", (self._active_implementation.NAME, error))

        self._active_implementation = None
        self._is_mapping_port = False

    def _start_renewal_timer(self) -> None:
        self._cancel_renewal_timer()
        self._timer = events.schedule(delay=self.RENEWAL_INTERVAL, callback=self.add_port_mapping)

    def _cancel_renewal_timer(self) -> None:
        events.cancel_scheduled(self._timer)

    def set_port(self, port: int, local_ip_address) -> None:

        self._natpmp.set_port(port, local_ip_address)
        self._upnp.set_port(port, local_ip_address)

        self._has_port = (port is not None)

    def add_port_mapping(self, blocking: bool = False) -> bool:
        """When blocking, returns False if the port belongs to another computer of the network."""

        # Check if we want to do a port mapping
        if not config.sections["server"]["upnp"]:
            return True

        if not self._has_port:
            return True

        is_ours = True

        # Do the port mapping
        if blocking:
            is_ours = self._add_port_mapping()
        else:
            Thread(target=self._add_port_mapping, name="AddPortmapping").start()

        # Renew port mapping entry regularly
        self._start_renewal_timer()
        return is_ours

    def remove_port_mapping(self, blocking: bool = False) -> None:

        self._cancel_renewal_timer()

        if blocking:
            self._remove_port_mapping()
            return

        Thread(target=self._remove_port_mapping, name="RemovePortmapping").start()
