import socket
import socketserver
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from tests.support.trickle_mode import TrickleMode
from tests.support.trickle_server import TrickleServer

STEP_SECONDS: Final[float] = 0.2
MAX_STEPS: Final[int] = 100
MAX_REQUEST_BYTES: Final[int] = 65_536
MAX_REQUEST_READS: Final[int] = 64
REQUEST_END: Final[bytes] = b"\r\n\r\n"
BODY_HEAD: Final[bytes] = (
    b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
    b"Content-Length: 100000\r\n\r\n<html><body>"
)
OPENINGS: Final[Mapping[TrickleMode, bytes]] = MappingProxyType(
    {
        TrickleMode.HEADER_BYTES: b"HTTP/1.1 200 OK\r\nX-Trickle: ",
        TrickleMode.CONTINUE_FLOOD: b"",
        TrickleMode.SILENT: b"",
        TrickleMode.BODY_BYTES: BODY_HEAD,
    }
)
PIECES: Final[Mapping[TrickleMode, bytes]] = MappingProxyType(
    {
        TrickleMode.HEADER_BYTES: b"x",
        TrickleMode.CONTINUE_FLOOD: b"HTTP/1.1 100 Continue\r\n\r\n",
        TrickleMode.SILENT: b"",
        TrickleMode.BODY_BYTES: b"x",
    }
)


class TrickleHandler(socketserver.BaseRequestHandler):
    """Answers one connection to the trickle server the way its ``TrickleMode`` says.

    It reads the request headers, records the request line, sends the mode's opening,
    then one piece every ``STEP_SECONDS`` for at most ``MAX_STEPS`` steps. Between
    pieces it watches the connection: when the client closes it, the hang-up is
    recorded and the answer ends.
    """

    def handle(self) -> None:
        """Read the request, then answer it slowly until the client or the server stops.

        Raises:
            TypeError: If the connection is not a socket.
        """
        server = self._trickle_server()
        connection = self.request
        if not isinstance(connection, socket.socket):
            raise TypeError(f"TrickleHandler needs a socket, got {type(connection)}")
        line = self._request_line(connection)
        if line is None:
            return
        server.record_request(line)
        if self._answer(server, connection):
            server.record_hangup()

    def _trickle_server(self) -> TrickleServer:
        """The server that accepted this connection."""
        server = self.server
        if not isinstance(server, TrickleServer):
            raise TypeError(f"TrickleHandler needs a TrickleServer, got {type(server)}")
        return server

    def _request_line(self, connection: socket.socket) -> str | None:
        """Read the request headers and return the request line, or None if none came."""
        connection.settimeout(STEP_SECONDS * MAX_STEPS)
        received = b""
        for _ in range(MAX_REQUEST_READS):
            if REQUEST_END in received or len(received) > MAX_REQUEST_BYTES:
                break
            try:
                chunk = connection.recv(MAX_REQUEST_BYTES)
            except OSError:
                return None
            if not chunk:
                return None
            received += chunk
        return received.split(b"\r\n", 1)[0].decode("latin-1")

    def _answer(self, server: TrickleServer, connection: socket.socket) -> bool:
        """Send the opening and the pieces of the current mode.

        Returns:
            True when the client hung up while the answer was still going.
        """
        mode = server.mode
        piece = PIECES[mode]
        try:
            connection.sendall(OPENINGS[mode])
        except OSError:
            return True
        for _ in range(MAX_STEPS):
            if self._hung_up(connection):
                return True
            if server.is_stopping:
                return False
            try:
                connection.sendall(piece)
            except OSError:
                return True
        return False

    def _hung_up(self, connection: socket.socket) -> bool:
        """Wait one step for the client to close the connection.

        Returns:
            True when the client closed or broke the connection during the step.
        """
        connection.settimeout(STEP_SECONDS)
        try:
            data = connection.recv(MAX_REQUEST_BYTES)
        except TimeoutError:
            return False
        except OSError:
            return True
        return not data
