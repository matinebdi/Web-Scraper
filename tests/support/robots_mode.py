from enum import Enum


class RobotsMode(Enum):
    """How the sample site answers a request for ``/robots.txt``.

    Attributes:
        FILE: Serve ``robots.txt`` from the data folder with status 200. The default.
        MISSING: Answer 404, as a site without a robots.txt does.
        SERVER_ERROR: Answer 503, as a site that is down does.
        SLOW: Serve the file only after the delay the test chose, so a client
            whose timeout is shorter than that delay gives up first.
    """

    FILE = "file"
    MISSING = "missing"
    SERVER_ERROR = "server error"
    SLOW = "slow"
