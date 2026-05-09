"""Compatibility wrapper for legacy import path.

Use domains.events.infra.event_store for new code.
"""

from domains.events.event_store_infra import *  # noqa: F401,F403
