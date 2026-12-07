import math
import threading
import time
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.sources.guarded_adapter import GuardedAdapter
from scrapelab.core.sources.request_guard import ACTIVE_GUARD, WATCHER_THREAD_NAME, RequestGuard
from tests.support.sample_site import SampleSite
from tests.support.trickle_mode import TrickleMode
from tests.support.trickle_server import TrickleServer

SOCKET_TIMEOUT_SECONDS: Final[float] = 30.0
GUARD_TIMEOUT_SECONDS: Final[float] = 0.5
STOP_AFTER_SECONDS: Final[float] = 0.3
SLACK_SECONDS: Final[float] = 1.0
HANGUP_WAIT_SECONDS: Final[float] = 2.0


class TestRequestGuard:
    """Behaviour of RequestGuard: it cuts one request at its deadline or on Stop."""

    @pytest.mark.parametrize("timeout", [0.0, -1.0, math.inf, math.nan])
    def test_timeout_must_be_positive_and_finite(self, timeout: float) -> None:
        """A time limit that is not a positive finite number is refused."""
        with pytest.raises(ValueError, match="timeout_seconds"):
            RequestGuard(CancelFlag(), timeout)

    def test_guard_is_used_once(self) -> None:
        """Entering a guard a second time is refused."""
        guard = RequestGuard(CancelFlag(), GUARD_TIMEOUT_SECONDS)
        with guard:
            pass
        with pytest.raises(RuntimeError, match="only once"), guard:
            pass

    def test_guard_is_active_only_inside_its_block(self) -> None:
        """Inside the block the guard is the thread's active guard; afterwards none is."""
        guard = RequestGuard(CancelFlag(), GUARD_TIMEOUT_SECONDS)
        assert ACTIVE_GUARD.get() is None
        with guard:
            assert ACTIVE_GUARD.get() is guard
        assert ACTIVE_GUARD.get() is None
        assert not guard.tripped

    def test_attach_refuses_what_is_not_a_connection(self) -> None:
        """Only a ``urllib3`` HTTP connection can be watched."""
        with pytest.raises(TypeError, match="cannot watch"):
            RequestGuard(CancelFlag(), GUARD_TIMEOUT_SECONDS).attach(object())

    def test_quick_request_is_left_alone(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A request that ends in time is answered normally, and nothing is cut."""
        GuardedAdapter.install(http_session)
        guard = RequestGuard(CancelFlag(), SOCKET_TIMEOUT_SECONDS)
        with guard:
            response = http_session.get(
                sample_site.url("/index.html"), timeout=SOCKET_TIMEOUT_SECONDS
            )
        assert response.status_code == 200
        assert not guard.tripped
        assert not guard.expired

    def test_deadline_cuts_a_trickling_header(
        self, trickle_server: TrickleServer, http_session: requests.Session
    ) -> None:
        """A header that never ends is cut once the guard's time is up."""
        trickle_server.set_mode(TrickleMode.HEADER_BYTES)
        guard = RequestGuard(CancelFlag(), GUARD_TIMEOUT_SECONDS)
        elapsed = self._request_under(guard, trickle_server, http_session)
        assert guard.tripped
        assert guard.expired
        assert elapsed < GUARD_TIMEOUT_SECONDS + SLACK_SECONDS
        self._assert_closed_and_unwatched(trickle_server)

    def test_stop_cuts_a_silent_server(
        self, trickle_server: TrickleServer, http_session: requests.Session
    ) -> None:
        """A server that says nothing is cut as soon as the flag is raised."""
        trickle_server.set_mode(TrickleMode.SILENT)
        cancel = CancelFlag()
        guard = RequestGuard(cancel, SOCKET_TIMEOUT_SECONDS)
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        timer.start()
        try:
            elapsed = self._request_under(guard, trickle_server, http_session)
        finally:
            timer.cancel()
        assert guard.tripped
        assert not guard.expired
        assert elapsed < STOP_AFTER_SECONDS + SLACK_SECONDS
        self._assert_closed_and_unwatched(trickle_server)

    def _request_under(
        self, guard: RequestGuard, server: TrickleServer, session: requests.Session
    ) -> float:
        """Send one request under the guard, expect it to fail, and return how long it took."""
        GuardedAdapter.install(session)
        started = time.monotonic()
        with pytest.raises(OSError), guard:
            session.get(server.url("/index.html"), timeout=SOCKET_TIMEOUT_SECONDS)
        return time.monotonic() - started

    def _assert_closed_and_unwatched(self, server: TrickleServer) -> None:
        """The client hung up on the server, and no guard thread is left running."""
        assert server.wait_for_hangups(1, HANGUP_WAIT_SECONDS)
        names = {thread.name for thread in threading.enumerate()}
        assert WATCHER_THREAD_NAME not in names
