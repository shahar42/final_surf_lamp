"""
Fetch a beach's conditions as soon as a lamp is placed there.

The background processor only updates beaches that have lamps, every 15
minutes. Without this, the first lamp at a beach waits for the next cycle.
"""

import logging
import os
import sys
import threading

from data_base import Location, SessionLocal, engine

# append, not insert: the processor directory has its own config.py
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.append(os.path.join(_ROOT, 'surf-lamp-processor'))
from location_updater import update_location
from log_redaction import RedactingFormatter

logger = logging.getLogger(__name__)


def mask_api_keys_in_logs():
    """The fetch code logs weather URLs, and those contain an API key."""
    for handler in logging.getLogger().handlers:
        handler.setFormatter(RedactingFormatter(logging.BASIC_FORMAT))


def refresh_in_background(location):
    """Start updating the beach. Returns the thread, for callers that want to wait."""
    thread = threading.Thread(target=refresh_if_stale, args=(location,), daemon=True)
    thread.start()
    return thread


def refresh_if_stale(location):
    """Update the beach unless it already has fresh readings.

    A failure is only logged: the processor's next cycle covers this beach.
    """
    try:
        db = SessionLocal()
        try:
            record = db.query(Location).filter(Location.location == location).first()
            if record and record.is_fresh:
                return
        finally:
            db.close()
        logger.info(f"🌊 No fresh data for {location} - fetching now")
        update_location(engine, location)
    except Exception as e:
        logger.error(f"❌ Immediate refresh failed for {location}: {e}")
