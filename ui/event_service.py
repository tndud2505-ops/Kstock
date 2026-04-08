"""Deprecated compatibility wrapper.

Canonical implementation moved to domains.events.*.
This module remains only for backward compatibility and is a removal candidate.
"""

from domains.events.application.watchlist_event_service import *  # noqa: F401,F403
from domains.events.domain.event_summary import *  # noqa: F401,F403
