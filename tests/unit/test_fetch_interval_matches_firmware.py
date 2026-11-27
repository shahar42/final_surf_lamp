"""
The lamp fetch interval is defined twice, once per repo:

  shared_config.LAMP_FETCH_INTERVAL_MINUTES  (backend: sent to the lamp, dashboard, chat bot)
  ocean_pulse firmware/src/WebServerHandler.cpp FETCH_INTERVAL  (what the lamp actually uses)

This test parses the firmware constant and requires both to match.
The firmware repo is located via OCEAN_PULSE_DIR (default ~/ocean_pulse); the
test is skipped when it is not checked out.
"""

import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from shared_config import LAMP_FETCH_INTERVAL_MS  # noqa: E402

FIRMWARE_DIR = os.environ.get("OCEAN_PULSE_DIR", os.path.expanduser("~/ocean_pulse"))
HANDLER_CPP = os.path.join(FIRMWARE_DIR, "firmware", "src", "WebServerHandler.cpp")


@pytest.mark.unit
@pytest.mark.skipif(not os.path.exists(HANDLER_CPP), reason=f"firmware not found at {HANDLER_CPP}")
def test_fetch_interval_matches_firmware():
    with open(HANDLER_CPP, encoding="utf-8") as f:
        match = re.search(r"const unsigned long FETCH_INTERVAL\s*=\s*(\d+)", f.read())
    assert match, "FETCH_INTERVAL not found in WebServerHandler.cpp"
    assert int(match.group(1)) == LAMP_FETCH_INTERVAL_MS
