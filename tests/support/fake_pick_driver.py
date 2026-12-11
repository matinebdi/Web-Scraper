from typing import Final

from scrapelab.core.pick.pick_script import ARM_SCRIPT, POLL_SCRIPT

from tests.support.fake_web_driver import FakeWebDriver

WAITING_REPLY: Final[dict[str, bool]] = {"waiting": True}
MAX_RECORDED_PICK_CALLS: Final[int] = 10_000


class FakePickDriver(FakeWebDriver):
    """A browser stand-in whose page answers the picking scripts with scripted replies.

    The arm script is counted and answers True. Each poll takes the next scripted reply,
    oldest first; an exception among them is raised instead, as Chrome raises when the
    window was closed. Once the replies are used up, every poll answers that the page is
    still waiting. Every other script is answered as ``FakeWebDriver`` answers it. A test
    can make the browser show another address once the page is armed, as a page that
    moves away while the user looks at it.

    Attributes:
        arm_count: How many times the arm script was run.
        poll_count: How many times the poll script was run.
        script_arguments: The arguments of every picking script run, oldest first.
    """

    def __init__(self, replies: tuple[object, ...] = (), moved_to: str | None = None) -> None:
        """Create a browser stand-in for picking.

        Args:
            replies: What the poll script answers, one per poll, oldest first; an
                ``Exception`` among them is raised by that poll.
            moved_to: The address the browser shows once the page was armed; None keeps
                the loaded address.
        """
        super().__init__()
        self._moved_to: Final[str | None] = moved_to
        self._replies: Final[list[object]] = list(replies)
        self._script_arguments: Final[list[tuple[object, ...]]] = []
        self._arm_count = 0
        self._poll_count = 0

    def __repr__(self) -> str:
        """Name the stand-in without touching the base class's session."""
        return f"FakePickDriver(replies left={len(self._replies)})"

    @property
    def arm_count(self) -> int:
        """How many times the arm script was run."""
        return self._arm_count

    @property
    def poll_count(self) -> int:
        """How many times the poll script was run."""
        return self._poll_count

    @property
    def current_url(self) -> str:
        """``moved_to`` once the page was armed, otherwise what ``FakeWebDriver`` shows."""
        if self._moved_to is not None and self._arm_count > 0:
            return self._moved_to
        return super().current_url

    @property
    def script_arguments(self) -> tuple[tuple[object, ...], ...]:
        """The arguments of every picking script run, oldest first."""
        return tuple(self._script_arguments)

    def execute_script(self, script: str, *args: object) -> object:
        """Answer the picking scripts as scripted, and the others as ``FakeWebDriver`` does.

        Args:
            script: The JavaScript the caller would run.
            *args: Its arguments, recorded for picking scripts.

        Returns:
            True for the arm script, the next scripted reply for the poll script, and the
            base class's answer for any other script.

        Raises:
            Exception: A scripted exception, for the poll it stands in for.
            OverflowError: If more than ``MAX_RECORDED_PICK_CALLS`` picking scripts ran.
        """
        if script not in (ARM_SCRIPT, POLL_SCRIPT):
            return super().execute_script(script, *args)
        if len(self._script_arguments) >= MAX_RECORDED_PICK_CALLS:
            raise OverflowError(f"more than {MAX_RECORDED_PICK_CALLS} picking scripts recorded")
        self._script_arguments.append(args)
        if script == ARM_SCRIPT:
            self._arm_count += 1
            return True
        self._poll_count += 1
        if not self._replies:
            return dict(WAITING_REPLY)
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
