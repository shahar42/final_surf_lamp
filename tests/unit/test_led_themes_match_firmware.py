"""
LED themes are defined twice, once per repo:

  shared_config.LED_THEMES             (backend: validation, dashboard previews, chat bot)
  ocean_pulse firmware/src/Themes.cpp  (what the lamp actually displays)

A theme id the firmware does not know silently falls back to classic_surf on the
lamp, and a colour mismatch makes the dashboard preview lie. This test parses
Themes.cpp and requires both copies to match exactly.

The firmware repo is located via OCEAN_PULSE_DIR (default ~/ocean_pulse); the
test is skipped when it is not checked out.
"""

import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from shared_config import DEFAULT_LED_THEME, LED_THEMES  # noqa: E402

FIRMWARE_DIR = os.environ.get("OCEAN_PULSE_DIR", os.path.expanduser("~/ocean_pulse"))
THEMES_CPP = os.path.join(FIRMWARE_DIR, "firmware", "src", "Themes.cpp")

# if (theme == "id") { // comment \n return {CHSV(h, s, v), CHSV(...), CHSV(...)};
THEME_RE = re.compile(r'theme == "(\w+)"\)\s*\{.*?return \{([^;]*)\};', re.S)
CHSV_RE = re.compile(r"CHSV\((\d+),\s*(\d+),\s*(\d+)\)")
LEGACY_IDS = {"dark"}  # firmware-only, kept for old lamps; not offered on the dashboard


def firmware_themes():
    with open(THEMES_CPP, encoding="utf-8") as f:
        text = f.read()
    themes = {}
    for theme_id, body in THEME_RE.findall(text):
        wave, wind, period = ([int(n) for n in c] for c in CHSV_RE.findall(body))
        themes[theme_id] = {"wave": wave, "wind": wind, "period": period}
    return themes


@pytest.mark.unit
@pytest.mark.skipif(not os.path.exists(THEMES_CPP), reason=f"firmware not found at {THEMES_CPP}")
class TestLedThemesMatchFirmware:
    def test_same_theme_ids(self):
        assert set(firmware_themes()) - LEGACY_IDS == set(LED_THEMES)

    def test_same_colours(self):
        firmware = firmware_themes()
        for theme_id, theme in LED_THEMES.items():
            for strip in ("wave", "wind", "period"):
                assert theme[strip] == firmware[theme_id][strip], (
                    f"{theme_id}.{strip}: shared_config {theme[strip]} != Themes.cpp {firmware[theme_id][strip]}"
                )

    def test_default_theme_exists(self):
        assert DEFAULT_LED_THEME in LED_THEMES
