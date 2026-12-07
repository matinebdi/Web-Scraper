from enum import Enum


class TrickleMode(Enum):
    """How the trickling server answers every request it receives.

    Every mode keeps each single wait of the client far shorter than any client timeout,
    so only a limit on the total time of a request, or a cut on Stop, ends it early.

    Attributes:
        HEADER_BYTES: Send a status line, then one byte of a header line that never
            ends, one byte every step.
        CONTINUE_FLOOD: Send an interim ``100 Continue`` answer every step, and never
            the final answer.
        SILENT: Read the request and send nothing at all.
        BODY_BYTES: Send the complete headers of an HTML page at once, then one byte of
            its body every step; the declared length is never reached.
    """

    HEADER_BYTES = "header bytes"
    CONTINUE_FLOOD = "continue flood"
    SILENT = "silent"
    BODY_BYTES = "body bytes"
