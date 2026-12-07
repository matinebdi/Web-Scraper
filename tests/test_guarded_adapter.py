from typing import Final

import requests
from requests.adapters import HTTPAdapter

from scrapelab.core.sources.guarded_adapter import GuardedAdapter
from scrapelab.core.sources.guarded_pool import GuardedPool
from scrapelab.core.sources.guarded_tls_pool import GuardedTlsPool
from tests.support.sample_site import SampleSite

REQUEST_TIMEOUT_SECONDS: Final[float] = 5.0
PROXY_URL: Final[str] = "http://127.0.0.1:9"


class TestGuardedAdapter:
    """Behaviour of GuardedAdapter: the standard adapter with guarded connection pools."""

    def test_install_mounts_one_adapter_for_each_scheme(
        self, http_session: requests.Session
    ) -> None:
        """After ``install`` both http and https go through a guarded adapter."""
        GuardedAdapter.install(http_session)
        assert isinstance(http_session.get_adapter("http://example.com/"), GuardedAdapter)
        assert isinstance(http_session.get_adapter("https://example.com/"), GuardedAdapter)

    def test_install_twice_keeps_the_first_adapters(self, http_session: requests.Session) -> None:
        """A second ``install`` leaves the mounted adapters, and their pools, in place."""
        GuardedAdapter.install(http_session)
        first = http_session.get_adapter("http://example.com/")
        GuardedAdapter.install(http_session)
        assert http_session.get_adapter("http://example.com/") is first

    def test_install_replaces_a_standard_adapter(self, http_session: requests.Session) -> None:
        """A standard adapter mounted for a scheme is replaced by a guarded one."""
        http_session.mount("https://", HTTPAdapter())
        GuardedAdapter.install(http_session)
        assert isinstance(http_session.get_adapter("https://example.com/"), GuardedAdapter)

    def test_pools_are_guarded_for_both_schemes(self) -> None:
        """The adapter's pool manager opens guarded pools; nothing is connected for that."""
        adapter = GuardedAdapter()
        manager = adapter.poolmanager
        assert isinstance(manager.connection_from_url("http://example.com/"), GuardedPool)
        assert isinstance(manager.connection_from_url("https://example.com/"), GuardedTlsPool)
        adapter.close()

    def test_pools_through_an_http_proxy_are_guarded(self) -> None:
        """A manager for an HTTP proxy opens guarded pools too."""
        adapter = GuardedAdapter()
        manager = adapter.proxy_manager_for(PROXY_URL)
        assert manager.pool_classes_by_scheme == {"http": GuardedPool, "https": GuardedTlsPool}
        adapter.close()

    def test_request_without_a_guard_works_as_usual(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Without an active guard a request is answered as with the standard adapter."""
        GuardedAdapter.install(http_session)
        response = http_session.get(sample_site.url("/index.html"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 200
        assert "<h1>Sample Shop</h1>" in response.text
