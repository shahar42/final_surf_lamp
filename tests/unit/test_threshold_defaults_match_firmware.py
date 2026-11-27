"""
The default alert thresholds are defined twice, once per repo:

  shared_config.DEFAULT_WAVE_THRESHOLD_M / DEFAULT_WIND_THRESHOLD_KNOTS   (backend)
  ocean_pulse firmware/src/WebServerHandler.cpp DEFAULT_*_THRESHOLD_*      (lamp fallback)

This test parses the firmware defines and requires both to match.
The firmware repo is located via OCEAN_PULSE_DIR (default ~/ocean_pulse); the
test is skipped when it is not checked out.
"""

import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from shared_config import DEFAULT_WAVE_THRESHOLD_M, DEFAULT_WIND_THRESHOLD_KNOTS  # noqa: E402

FIRMWARE_DIR = os.environ.get("OCEAN_PULSE_DIR", os.path.expanduser("~/ocean_pulse"))
HANDLER_CPP = os.path.join(FIRMWARE_DIR, "firmware", "src", "WebServerHandler.cpp")


def firmware_define(name):
    with open(HANDLER_CPP, encoding="utf-8") as f:
        match = re.search(rf"#define {name}\s+([\d.]+)", f.read())
    assert match, f"{name} not found in WebServerHandler.cpp"
    return float(match.group(1))


@pytest.mark.unit
@pytest.mark.skipif(not os.path.exists(HANDLER_CPP), reason=f"firmware not found at {HANDLER_CPP}")
class TestThresholdDefaultsMatchFirmware:
    def test_wave(self):
        assert firmware_define("DEFAULT_WAVE_THRESHOLD_CM") == DEFAULT_WAVE_THRESHOLD_M * 100

    def test_wind(self):
        assert firmware_define("DEFAULT_WIND_SPEED_THRESHOLD_KNOTS") == DEFAULT_WIND_THRESHOLD_KNOTS
