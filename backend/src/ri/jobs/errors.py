"""Which failures say something is wrong with a whole lane of work, and which are one address's or one moment's problem.

A lane that stops itself after repeated failures (the research sprint: "the last three profiles all failed") must not stop for a
provider asking us to slow down (429), a timeout, a 5xx or a dropped connection: those pass, and the queue retries them. A host that
does not resolve or a certificate that has expired is permanent for that one address, but says nothing about the next company. Only the
rest (a refused key, an empty account, a request the provider no longer accepts, a broken answer) is a reason to hold the lane.

Failures are often stored as text only (a research row's ``error``), so the words are read as well as the error class."""
from __future__ import annotations

import re

TRANSIENT_CLASSES = frozenset({"rate_limited", "transient_network", "server_error", "timeout"})
ONE_ADDRESS_CLASSES = frozenset({"not_found", "tls_invalid"})

_TRANSIENT = re.compile(
    r"\b429\b|rate[ -]?limit|too many requests|timed? ?out|timeout|connecttimeout|readtimeout|pooltimeout|connecterror|readerror|"
    r"remoteprotocolerror|connection (reset|refused|aborted|closed)|transienterror|servererror|\b5\d\d\b server error|server error|"
    r"service unavailable|bad gateway|gateway timeout|overloaded|did not answer \((transient_network|server_error|rate_limited|timeout)\)|"
    r"try again in a few minutes", re.I)
_ONE_ADDRESS = re.compile(r"host does not resolve|name or service not known|nodename nor servname|getaddrinfo|certificate|ssl|tls_invalid", re.I)


def is_transient(error_class: str | None = None, text: str | None = None) -> bool:
    """A failure that may pass if tried again later: 429, timeouts, 5xx, connection errors."""
    if error_class in TRANSIENT_CLASSES:
        return True
    return bool(text and _TRANSIENT.search(text))


def is_one_address(error_class: str | None = None, text: str | None = None) -> bool:
    """A failure that is permanent for one address only: the host does not resolve, or its certificate is expired or wrong."""
    if error_class in ONE_ADDRESS_CLASSES:
        return True
    return bool(text and _ONE_ADDRESS.search(text))


def holds_a_lane(error_class: str | None = None, text: str | None = None) -> bool:
    """True for a failure that may repeat for every item of the lane (bad key, no credit, a refused request, an unreadable answer)."""
    return not (is_transient(error_class, text) or is_one_address(error_class, text))
