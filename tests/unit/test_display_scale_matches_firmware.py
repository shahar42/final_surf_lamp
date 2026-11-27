"""
The lamp's LED scale is defined twice, once per repo:

  shared_config.LAMP_DISPLAY_SCALE                    (backend: dashboard lamp preview)
  ocean_pulse firmware/src/config/models/current_lamp.h  (what the lamp actually shows)

A mismatch makes the dashboard preview show different levels than the lamp.
This test parses the production model header and requires both to match.
The firmware repo is located via OCEAN_PULSE_DIR (default ~/ocean_pulse); the
test is skipped when it is not checked out.
"""

import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from shared_config import LAMP_DISPLAY_SCALE  # noqa: E402

FIRMWARE_DIR = os.environ.get("OCEAN_PULSE_DIR", os.path.expanduser("~/ocean_pulse"))
MODEL_H = os.path.join(FIRMWARE_DIR, "firmware", "src", "config", "models", "current_lamp.h")


def production_defines():
    """#defines of current_lamp.h, with strip indices from the LAMP_MODE_PRODUCTION_V0 block."""
    with open(MODEL_H, encoding="utf-8") as f:
        text = f.read()
    production = text.split("#ifdef LAMP_MODE_PRODUCTION_V0", 1)[1].split("#else", 1)[0]
    shared = re.sub(r"#ifdef LAMP_MODE_PRODUCTION_V0.*?#endif", "", text, flags=re.S)
    defines = {}
    for block in (shared, production):
        defines.update((k, float(v)) for k, v in re.findall(r"#define (\w+)\s+([\d.]+)\b", block))
    return defines


@pytest.mark.unit
@pytest.mark.skipif(not os.path.exists(MODEL_H), reason=f"firmware not found at {MODEL_H}")
class TestDisplayScaleMatchesFirmware:
    def test_strip_lengths(self):
        d = production_defines()
        for strip in ("WAVE_HEIGHT", "WIND_SPEED", "WAVE_PERIOD"):
            length = abs(d[f"{strip}_TOP"] - d[f"{strip}_BOTTOM"]) + 1
            assert length == LAMP_DISPLAY_SCALE["leds_per_strip"], f"{strip} strip has {length} LEDs"

    def test_wave_max(self):
        assert production_defines()["MAX_WAVE_HEIGHT_METERS"] == LAMP_DISPLAY_SCALE["wave_max_m"]

    def test_wind_max(self):
        assert production_defines()["MAX_WIND_SPEED_KNOTS"] == LAMP_DISPLAY_SCALE["wind_max_knots"]
