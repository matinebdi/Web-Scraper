from typing import TYPE_CHECKING

from urllib3.connectionpool import HTTPSConnectionPool

from scrapelab.core.sources.request_guard import ACTIVE_GUARD

if TYPE_CHECKING:
    from urllib3._base_connection import BaseHTTPConnection


class GuardedTlsPool(HTTPSConnectionPool):
    """A pool of https connections that shows every connection it lends to the request guard.

    It is ``urllib3``'s own pool, certificate checks included, with one addition: when a
    connection is taken for a request, it is handed to the calling thread's active
    ``RequestGuard``, if there is one, before the TLS handshake, so the guard can cut
    the request. ``GuardedAdapter`` installs it for https.
    """

    def _get_conn(self, timeout: float | None = None) -> "BaseHTTPConnection":
        """Take a connection from the pool and hand it to the active request guard.

        Args:
            timeout: Longest wait for a free connection, in seconds, as ``urllib3`` uses it.

        Returns:
            The connection, connected or not yet.
        """
        connection = super()._get_conn(timeout)
        guard = ACTIVE_GUARD.get()
        if guard is not None:
            guard.attach(connection)
        return connection
