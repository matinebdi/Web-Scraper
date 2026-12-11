import threading
import time
from typing import Final

import pytest
from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.sign_in_gate import STOP_CHECK_SECONDS, SignInGate
from scrapelab.core.errors import RunCancelledError

SHORT_WAIT_SECONDS: Final[float] = 0.2
LONG_WAIT_SECONDS: Final[float] = 30.0
ACT_AFTER_SECONDS: Final[float] = 0.1
PROMPT_RETURN_SECONDS: Final[float] = 2.0
JOIN_TIMEOUT_SECONDS: Final[float] = 5.0


class TestSignInGate:
    """Checks the gate a run waits at while the user signs in."""

    def test_new_gate_is_closed(self) -> None:
        """A run's gate starts closed."""
        assert SignInGate().is_open is False

    def test_opening_from_another_thread_ends_the_wait(self) -> None:
        """Continue pressed in the window lets the waiting run go on at once."""
        gate = SignInGate()
        timer = threading.Timer(ACT_AFTER_SECONDS, gate.open)
        started = time.monotonic()
        timer.start()
        opened = gate.wait(CancelFlag(), LONG_WAIT_SECONDS)
        timer.join(JOIN_TIMEOUT_SECONDS)
        assert opened is True
        assert gate.is_open is True
        assert time.monotonic() - started < PROMPT_RETURN_SECONDS

    def test_wait_ends_when_the_time_is_up(self) -> None:
        """Nobody pressing Continue ends the wait after the timeout, with False."""
        gate = SignInGate()
        started = time.monotonic()
        assert gate.wait(CancelFlag(), SHORT_WAIT_SECONDS) is False
        elapsed = time.monotonic() - started
        assert SHORT_WAIT_SECONDS * 0.9 <= elapsed < PROMPT_RETURN_SECONDS
        assert gate.is_open is False

    def test_stop_during_the_wait_raises_within_a_fraction_of_a_second(self) -> None:
        """Stop pressed while the run waits ends the wait as a cancelled run."""
        gate = SignInGate()
        cancel = CancelFlag()
        timer = threading.Timer(ACT_AFTER_SECONDS, cancel.cancel)
        timer.start()
        with pytest.raises(RunCancelledError):
            gate.wait(cancel, LONG_WAIT_SECONDS)
        stopped = time.monotonic()
        timer.join(JOIN_TIMEOUT_SECONDS)
        assert time.monotonic() - stopped < PROMPT_RETURN_SECONDS
        assert STOP_CHECK_SECONDS < 1.0

    def test_stop_before_the_wait_raises_at_once(self) -> None:
        """A run already stopped does not wait at all."""
        cancel = CancelFlag()
        cancel.cancel()
        with pytest.raises(RunCancelledError):
            SignInGate().wait(cancel, LONG_WAIT_SECONDS)

    def test_opened_before_the_wait_does_not_wait(self) -> None:
        """A gate opened before the run reaches it lets the run through at once."""
        gate = SignInGate()
        gate.open()
        started = time.monotonic()
        assert gate.wait(CancelFlag(), LONG_WAIT_SECONDS) is True
        assert time.monotonic() - started < PROMPT_RETURN_SECONDS

    @pytest.mark.parametrize("seconds", [0.0, -1.0, float("inf"), float("nan")])
    def test_timeout_that_is_not_positive_and_finite_is_refused(self, seconds: float) -> None:
        """The wait is always bounded by a real, positive time."""
        with pytest.raises(ValueError, match="timeout_seconds"):
            SignInGate().wait(CancelFlag(), seconds)
