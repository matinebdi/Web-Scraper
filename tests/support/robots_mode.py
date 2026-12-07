from enum import Enum


class RobotsMode(Enum):
    """How the sample site answers a request for ``/robots.txt``.

    Attributes:
        FILE: Serve ``robots.txt`` from the data folder with status 200. The default.
        MISSING: Answer 404, as a site without a robots.txt does.
        SERVER_ERROR: Answer 503, as a site that is down does.
        TOO_MANY_REQUESTS: Answer 429, as a site that is rate-limiting the client does.
        SLOW: Serve the file only after the delay the test chose, so a client
            whose timeout is shorter than that delay gives up first.
        TRICKLE: Send the headers at once, then comment lines one small piece at a
            time over the trickle time the test chose, then the file; every wait
            between pieces is short, so only a client that limits the total time of
            the answer gives up.
        REDIRECT: Answer 302 to ``/robots-moved.txt``, a data file with other rules
            (it disallows ``/listing/`` instead of ``/private/``).
        REDIRECT_OUTSIDE: Answer 302 to ``/robots.txt`` on the ``localhost`` host name.
        OVERSIZED: Serve a file longer than ``MAX_ROBOTS_BYTES``: it disallows
            ``/private/``, has a ``Disallow: /index.html`` line that straddles the size
            limit, and a ``Disallow: /listing/`` line wholly past it.
    """

    FILE = "file"
    MISSING = "missing"
    SERVER_ERROR = "server error"
    TOO_MANY_REQUESTS = "too many requests"
    SLOW = "slow"
    TRICKLE = "trickle"
    REDIRECT = "redirect"
    REDIRECT_OUTSIDE = "redirect outside"
    OVERSIZED = "oversized"
