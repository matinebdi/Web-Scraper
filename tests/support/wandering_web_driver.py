from typing import Final

from tests.support.fake_web_driver import FakeWebDriver

MAX_ADDRESS_READS: Final[int] = 10_000


class WanderingWebDriver(FakeWebDriver):
    """A browser stand-in whose page leaves for another address after a number of looks.

    It behaves like ``FakeWebDriver`` until its address has been read ``stay_reads`` times;
    from then on it shows ``elsewhere``, as a page that redirects by script, or a user who
    clicks a link in a visible Chrome window, would.

    Attributes:
        address_reads: How many times the address was read.
    """

    def __init__(self, stay_reads: int, elsewhere: str) -> None:
        """Create a stand-in that wanders off after ``stay_reads`` looks at its address.

        Args:
            stay_reads: How many reads of the address still answer as ``FakeWebDriver``
                does, 0 or more.
            elsewhere: The address shown from then on.

        Raises:
            ValueError: If ``stay_reads`` is negative.
        """
        if stay_reads < 0:
            raise ValueError(f"stay_reads must not be negative, got {stay_reads}")
        super().__init__()
        self._stay_reads: Final[int] = stay_reads
        self._elsewhere: Final[str] = elsewhere
        self._address_reads = 0

    @property
    def address_reads(self) -> int:
        """How many times the address was read."""
        return self._address_reads

    @property
    def current_url(self) -> str:
        """The usual address for the first ``stay_reads`` reads, then ``elsewhere``.

        Raises:
            OverflowError: If the address was read more than ``MAX_ADDRESS_READS`` times.
        """
        if self._address_reads >= MAX_ADDRESS_READS:
            raise OverflowError(f"the address was read more than {MAX_ADDRESS_READS} times")
        self._address_reads += 1
        if self._address_reads > self._stay_reads:
            return self._elsewhere
        return str(super().current_url)
