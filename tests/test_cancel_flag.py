import threading
import time
from typing import Final

import pytest
from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.limits import MAX_DELAY_SECONDS

SHORT_WAIT_SECONDS: Final[float] = 0.05
LONG_WAIT_SECONDS: Final[float] = 10.0
PROMPT_RETURN_SECONDS: Final[float] = 2.0
JOIN_TIMEOUT_SECONDS: Final[float] = 5.0


class TestCancelFlag:
    """Checks the stop request shared between the window and the crawl."""

    def test_new_flag_is_not_cancelled(self) -> None:
        """A run starts without a stop request."""
        assert not CancelFlag().is_cancelled

    def test_cancel_is_remembered_and_repeatable(self) -> None:
        """After ``cancel()`` the flag stays raised, however often it is called."""
        flag = CancelFlag()
        flag.cancel()
        flag.cancel()
        assert flag.is_cancelled

    def test_wait_without_cancel_sleeps_the_full_pause(self) -> None:
        """An uncancelled wait lasts the whole pause and reports no stop."""
        flag = CancelFlag()
        started = time.monotonic()
        assert flag.wait(SHORT_WAIT_SECONDS) is False
        assert time.monotonic() - started >= SHORT_WAIT_SECONDS * 0.9

    def test_wait_after_cancel_returns_at_once(self) -> None:
        """A raised flag does not hold the politeness delay at all."""
        flag = CancelFlag()
        flag.cancel()
        started = time.monotonic()
        assert flag.wait(LONG_WAIT_SECONDS) is True
        assert time.monotonic() - started < PROMPT_RETURN_SECONDS

    def test_cancel_from_another_thread_ends_the_wait(self) -> None:
        """A stop requested by the window wakes the crawl in the middle of its pause."""
        flag = CancelFlag()
        timer = threading.Timer(SHORT_WAIT_SECONDS, flag.cancel)
        started = time.monotonic()
        timer.start()
        woke = flag.wait(LONG_WAIT_SECONDS)
        timer.join(JOIN_TIMEOUT_SECONDS)
        assert woke is True
        assert time.monotonic() - started < PROMPT_RETURN_SECONDS

    def test_zero_wait_reports_the_current_state(self) -> None:
        """A zero pause returns at once with whether a stop was requested."""
        flag = CancelFlag()
        assert flag.wait(0) is False
        flag.cancel()
        assert flag.wait(0) is True

    @pytest.mark.parametrize("seconds", [-0.1, MAX_DELAY_SECONDS + 1, float("nan")])
    def test_pause_outside_the_declared_range_is_rejected(self, seconds: float) -> None:
        """A negative, overlong or meaningless pause is a programming error."""
        with pytest.raises(ValueError, match="seconds"):
            CancelFlag().wait(seconds)
