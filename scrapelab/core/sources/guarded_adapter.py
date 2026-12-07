from typing import Any, Final

import requests
from requests.adapters import HTTPAdapter
from urllib3.connectionpool import HTTPConnectionPool
from urllib3.poolmanager import PoolManager

from scrapelab.core.sources.guarded_pool import GuardedPool
from scrapelab.core.sources.guarded_tls_pool import GuardedTlsPool

GUARDED_PREFIXES: Final[tuple[str, ...]] = ("http://", "https://")


class GuardedAdapter(HTTPAdapter):
    """The ``requests`` transport adapter that lets a ``RequestGuard`` cut a request.

    It is the standard adapter, certificate checks and connection reuse included, except
    that its connection pools, also those it opens through an HTTP proxy, are
    ``GuardedPool`` for http and ``GuardedTlsPool`` for https. They hand every
    connection a request takes to the calling thread's active ``RequestGuard``. A
    request sent without an active guard behaves exactly as with the standard adapter.

    ``install`` mounts one for http and one for https on a session; the robots gate and
    the HTTP page source do it for the session they are given, so any session works.
    """

    @classmethod
    def install(cls, session: requests.Session) -> None:
        """Mount a guarded adapter for http and for https on a session, unless one is there.

        Args:
            session: The session to equip; other mounted adapters are left as they are.
        """
        for prefix in GUARDED_PREFIXES:
            if not isinstance(session.get_adapter(prefix), cls):
                session.mount(prefix, cls())

    def init_poolmanager(
        self, connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any
    ) -> None:
        """Create the pool manager, then make it open guarded pools.

        Args:
            connections: Number of connection pools to keep.
            maxsize: Most connections kept in one pool.
            block: Whether a request waits for a free connection when a pool is full.
            **pool_kwargs: Passed on to ``urllib3``'s ``PoolManager`` unchanged.
        """
        super().init_poolmanager(connections, maxsize, block, **pool_kwargs)
        manager = self.poolmanager
        if isinstance(manager, PoolManager):
            manager.pool_classes_by_scheme = self._guarded_pools()

    def proxy_manager_for(self, proxy: str, **proxy_kwargs: Any) -> Any:
        """Return the manager for a proxy, making it open guarded pools as well.

        Args:
            proxy: Address of the proxy.
            **proxy_kwargs: Passed on to the standard adapter unchanged.

        Returns:
            The proxy's manager, kept for the next request through the same proxy.
        """
        manager = super().proxy_manager_for(proxy, **proxy_kwargs)
        if isinstance(manager, PoolManager) and manager.pool_classes_by_scheme.get("http") in (
            HTTPConnectionPool,
            GuardedPool,
        ):
            manager.pool_classes_by_scheme = self._guarded_pools()
        return manager

    def _guarded_pools(self) -> dict[str, type[HTTPConnectionPool]]:
        """A fresh table of the guarded pool class for each scheme."""
        return {"http": GuardedPool, "https": GuardedTlsPool}
